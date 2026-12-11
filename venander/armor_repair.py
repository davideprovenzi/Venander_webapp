"""Riparazione rapida armatura.

Agisce sulla vita totale dell'armatura (la riserva unica, vedi
venander/equipment.py). Chi ripara lo chiede, il Master decide quanti punti
tornano: la riserva sale fino al massimo e i pezzi restano alla stessa
percentuale. In combattimento è un'azione del proprio turno (frame della
tabella, spesi alla richiesta), fuori è gratis.
"""
import html
import uuid
from sqlalchemy.orm.attributes import flag_modified
from venander.combat import is_players_turn, spend_limb_frames
from venander.compendium import get_action_speed_rule
from venander.core import db, socketio
from venander.equipment import armor_pieces, armor_pool, set_equipment_current_hp, spread_armor_hp
from venander.models import Character
from venander.permissions import controls_character, emit_combat_error, is_master_request
from venander.serialization import emit_character_update, emit_to_masters
from venander.state import combat_state, pending_armor_repairs
from venander.undo import float_text, undoable


ARMOR_REPAIR_ACTION = "Riparazione rapida armatura"


def emit_armor_repairs(to=None):
    """Al Master l'elenco delle riparazioni in attesa della sua decisione."""
    requests = list(pending_armor_repairs.values())
    if to:
        socketio.emit("armor_repair_requests", requests, to=to)
    else:
        emit_to_masters("armor_repair_requests", requests)


@socketio.on("quick_armor_repair")
@undoable("Riparazione rapida armatura")
def handle_quick_armor_repair(data):
    data = data or {}
    char = db.session.get(Character, data.get("char_id"))
    if not controls_character(char):
        return

    pool = armor_pool(char)
    if pool["max_hp"] <= 0:
        emit_combat_error("Non indossi armatura da riparare.")
        return
    if pool["hp"] >= pool["max_hp"]:
        emit_combat_error("L'armatura è già intatta.")
        return
    if any(r["char_id"] == char.id for r in pending_armor_repairs.values()):
        emit_combat_error("C'è già una riparazione in attesa del Master.")
        return

    # In combattimento è un'azione del proprio turno, che costa frame
    cost_text = ""
    in_combat = combat_state.get("is_active") and any(int(e.get("id", -1)) == char.id for e in combat_state.get("turn_order", []))
    if in_combat:
        if not is_players_turn(char):
            emit_combat_error("La riparazione rapida si fa nel proprio turno.")
            return
        if not data.get("limb_shares"):
            emit_combat_error("In combattimento usa 'Altra azione' → Riparazione rapida armatura (costa frame).")
            return
        rule = get_action_speed_rule(ARMOR_REPAIR_ACTION)
        cost = int((rule or {}).get("frames", 0))
        limb_error = spend_limb_frames(char.id, data["limb_shares"], cost)
        if limb_error:
            emit_combat_error(limb_error)
            return
        cost_text = f" (<b>{cost} Frame</b>)"

    request_id = uuid.uuid4().hex
    pending_armor_repairs[request_id] = {
        "id": request_id,
        "char_id": char.id,
        "char_name": char.name,
        "hp": pool["hp"],
        "max_hp": pool["max_hp"]
    }
    emit_armor_repairs()
    socketio.emit("dice_result", {
        "name": char.name,
        "message": f"🔧 ripara l'armatura{cost_text} ({pool['hp']}/{pool['max_hp']}): il Master decide quanto.",
        "is_master_roll": False
    })


@socketio.on("armor_repair_apply")
@undoable("Riparazione armatura")
def handle_armor_repair_apply(data):
    """Il Master decide quanti punti tornano all'armatura (fino al massimo)."""
    if not is_master_request():
        return
    data = data or {}
    request_data = pending_armor_repairs.get(data.get("id"))
    if not request_data:
        return
    try:
        points = max(0, int(data.get("points", 0)))
    except (TypeError, ValueError):
        return
    pending_armor_repairs.pop(request_data["id"], None)

    char = db.session.get(Character, request_data["char_id"])
    if not char:
        emit_armor_repairs()
        return

    pool = armor_pool(char)
    new_total = min(pool["max_hp"], pool["hp"] + points)
    restored = new_total - pool["hp"]
    if restored:
        pieces = armor_pieces(char)
        target = spread_armor_hp(pieces, new_total)
        for piece in pieces:
            if target.get(piece["slot"], piece["hp"]) != piece["hp"]:
                set_equipment_current_hp(char, piece["slot"], target[piece["slot"]])
        flag_modified(char, "stats")
        db.session.commit()
        emit_character_update(char)
        float_text(char, f"🛡️ +{restored}", "heal")

    emit_armor_repairs()
    socketio.emit("dice_result", {
        "name": char.name,
        "message": f"🔧 armatura riparata: <b>+{restored}</b> ({new_total}/{pool['max_hp']}).",
        "is_master_roll": False
    })


@socketio.on("armor_repair_cancel")
def handle_armor_repair_cancel(data):
    """Il Master rifiuta la riparazione (i frame spesi in combattimento restano spesi)."""
    if not is_master_request():
        return
    request_data = pending_armor_repairs.pop((data or {}).get("id"), None)
    if not request_data:
        return
    emit_armor_repairs()
    socketio.emit("dice_result", {
        "name": "SISTEMA",
        "message": f"🔧 Il Master annulla la riparazione dell'armatura di <b>{html.escape(request_data['char_name'])}</b>.",
        "is_master_roll": False
    })
