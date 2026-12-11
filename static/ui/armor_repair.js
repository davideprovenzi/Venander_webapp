// Riparazione rapida dell'armatura: agisce sulla vita totale dell'armatura.
// Chi ripara lo chiede (pulsante del pannello armatura o "Altra azione" in
// combattimento), il Master decide quanti punti tornano (venander/armor_repair.py).
// Fa parte dell'interfaccia (static/ui/): i file condividono le variabili globali
// e vanno caricati nell'ordine di templates/index.html.

// Pulsante del pannello armatura (gratis fuori dal combattimento)
document.getElementById('btn-quick-armor-repair')?.addEventListener('click', () => {
    const charId = parseInt(document.getElementById('equipped-panel')?.dataset.charId);
    if (!charId) return;
    socket.emit('quick_armor_repair', { char_id: charId });
});

// Master: una richiesta alla volta, in una piccola finestra
(() => {
    const modal = document.createElement('div');
    modal.className = 'armor-repair-modal';
    modal.innerHTML = `
        <div class="armor-repair-box">
            <div class="armor-repair-title">🔧 Riparazione armatura</div>
            <div class="armor-repair-text"></div>
            <label class="armor-repair-label">Punti armatura ripristinati
                <input type="number" min="0" class="armor-repair-points">
            </label>
            <div class="armor-repair-actions">
                <button type="button" class="armor-repair-apply">Ripara</button>
                <button type="button" class="armor-repair-cancel">Annulla</button>
            </div>
            <div class="armor-repair-queue"></div>
        </div>`;
    document.body.appendChild(modal);

    const text = modal.querySelector('.armor-repair-text');
    const points = modal.querySelector('.armor-repair-points');
    const queueNote = modal.querySelector('.armor-repair-queue');
    let requests = [];
    let shownId = null;

    function render() {
        const current = isMaster ? requests[0] : null;
        if (!current) {
            modal.classList.remove('open');
            shownId = null;
            return;
        }
        // Il numero proposto (i punti mancanti) si mette solo all'apertura: non si perde quello scritto
        if (shownId !== current.id) {
            shownId = current.id;
            points.value = Math.max(0, current.max_hp - current.hp);
        }
        text.innerHTML = `<b>${escapeHtml(current.char_name)}</b> ripara l'armatura: ` +
            `<b>${current.hp}/${current.max_hp}</b>. Quanti punti ripristina?`;
        points.max = Math.max(0, current.max_hp - current.hp);
        queueNote.textContent = requests.length > 1 ? `Altre ${requests.length - 1} in attesa` : '';
        modal.classList.add('open');
        points.focus();
        points.select();
    }

    modal.querySelector('.armor-repair-apply').addEventListener('click', () => {
        if (!shownId) return;
        socket.emit('armor_repair_apply', { id: shownId, points: Math.max(0, parseInt(points.value) || 0) });
    });
    modal.querySelector('.armor-repair-cancel').addEventListener('click', () => {
        if (shownId) socket.emit('armor_repair_cancel', { id: shownId });
    });
    points.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') modal.querySelector('.armor-repair-apply').click();
    });

    socket.on('armor_repair_requests', (data) => {
        requests = Array.isArray(data) ? data : [];
        render();
    });
})();
