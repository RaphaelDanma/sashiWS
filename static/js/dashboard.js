const CLOTHES = ['XXS','XS','S','M','L','XL','XXL','XXXL'];
const SHOES = ['35','36','37','38','39','40','41','42','43','44','45','46','47'];
const CONDS = {'new_with_tags':'Neuf avec étiquette','new_without_tags':'Neuf sans étiquette','very_good':'Très bon état','good':'Bon état','satisfactory':'Satisfaisant'};
let cfg = {}, threshold = 75;

function switchTab(n) {
    document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
    document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));
    document.getElementById('page-'+n).classList.add('active');
    event.target.classList.add('active');
}
function toast(m) {
    const t=document.getElementById('toast'); t.textContent=m;
    t.classList.add('show'); setTimeout(()=>t.classList.remove('show'),3000);
}

let isAdmin = false;
let currentUser = '';

async function fetchData() {
    try {
        const [dr,cr] = await Promise.all([fetch('/api/data'),fetch('/api/config')]);
        if(dr.status===401||cr.status===401){window.location.href='/login';return;}
        const data = await dr.json(); cfg = await cr.json();

        // User context
        currentUser = data.username || cfg._username || '?';
        isAdmin = data.is_admin || cfg._is_admin || false;
        document.getElementById('user-badge').textContent = '👤 ' + currentUser + (isAdmin ? ' (admin)' : '');

        // Show/hide admin tabs
        document.getElementById('tab-searches').style.display = isAdmin ? '' : 'none';

        // Use user settings for threshold if available
        const us = cfg._user_settings || {};
        threshold = us.deal_threshold_percent || cfg.deal_threshold_percent || 75;

        updateStats(data); updateAvg(data.averages); updateDeals(data.recent_deals);
        updateSearches(); updateSettings();
        document.getElementById('last-update').textContent = new Date().toLocaleTimeString();
    } catch(e) { console.error(e); }
}

function updateStats(d) {
    const s=d.stats;
    const bar = document.getElementById('stats-bar');
    bar.innerHTML = `
        <div class="sitem">⏱️ <span class="sval">${d.uptime}</span></div>
        <div class="sitem">🔍 <span class="sval">${d.searches_count}</span> recherches</div>
        <div class="sitem">👀 <span class="sval">${d.total_seen.toLocaleString()}</span> articles vus</div>
        <div class="sitem">🔥 <span class="sval">${s.total_deals||0}</span> deals</div>
        <div class="sitem">📡 <span class="sval">${s.total_scans||0}</span> scans</div>
        <div class="sitem">❌ <span class="sval">${(s.filtered_negotiate||0)+(s.filtered_fake||0)+(s.filtered_condition||0)+(s.filtered_size||0)}</span> filtrés</div>
    `;
}

function updateAvg(avg) {}

function updateDeals(deals) {
    const c=document.getElementById('deals-feed');
    const domain = cfg.vinted_domain || 'www.vinted.fr';
    if(!deals||!deals.length){
        c.innerHTML=`<div class="feed-empty"><div class="feed-empty-icon">🔍</div><div class="feed-empty-text">En attente de deals...<br>Le bot surveille ${cfg.searches?.length||0} recherches</div></div>`;
        return;
    }
    c.innerHTML = deals.map(d=>{
        const cls = d.discount>=90?'embed-red':d.discount>=85?'embed-orange':'';
        const labelCls = d.discount>=90?'red':d.discount>=85?'orange':'green';
        const itemUrl = d.url ? (d.url.startsWith('http') ? d.url : 'https://'+domain+d.url) : '#';
        const thumb = d.photo ? `<img class="embed-thumb" src="${d.photo}" alt="" onerror="this.style.display='none'">` : `<div class="embed-thumb-placeholder">👟</div>`;

        return `<div class="embed ${cls}">
            <div class="embed-header">
                <div class="embed-avatar">🛍</div>
                <span class="embed-botname">Vinted Deal Hunter</span>
                <span class="embed-badge">BOT</span>
                <span class="embed-timestamp">${d.date||''} ${d.time||''}</span>
            </div>
            <div class="embed-label ${labelCls}">${d.label||'🔥 DEAL'}</div>
            <div class="embed-body">
                <div class="embed-content">
                    <a class="embed-title" href="${itemUrl}" target="_blank">${d.title||'?'}</a>
                    <div class="embed-fields">
                        <div class="embed-field"><div class="embed-field-name">💰 Prix</div><div class="embed-field-value">${(d.price||0).toFixed(2)} €</div></div>
                        <div class="embed-field"><div class="embed-field-name">📊 Moy.</div><div class="embed-field-value">${(d.avg_price||0).toFixed(2)} €</div></div>
                        <div class="embed-field"><div class="embed-field-name">📉 Réduc</div><div class="embed-field-value">-${d.discount||0}%</div></div>
                        <div class="embed-field"><div class="embed-field-name">🏷️ Marque</div><div class="embed-field-value">${d.brand||'?'}</div></div>
                        <div class="embed-field"><div class="embed-field-name">📏 Taille</div><div class="embed-field-value">${d.size||'?'}</div></div>
                        <div class="embed-field"><div class="embed-field-name">📦 État</div><div class="embed-field-value">${d.condition||'?'}</div></div>
                        <div class="embed-field"><div class="embed-field-name">👤 Vendeur</div><div class="embed-field-value">${d.seller||'?'}</div></div>
                        <div class="embed-field"><div class="embed-field-name">⭐ Réputation</div><div class="embed-field-value">${d.seller_rating||'?'}</div></div>
                        <div class="embed-field"><div class="embed-field-name">🔍 Recherche</div><div class="embed-field-value">${d.query||'?'}</div></div>
                    </div>
                </div>
                ${thumb}
            </div>
            <div class="embed-footer">
                <span class="embed-footer-text">ID: ${d.item_id||'?'}</span>
                <span class="embed-footer-dot">•</span>
                <span class="embed-footer-text">${d.date||''} à ${d.time||''}</span>
            </div>
        </div>`;
    }).join('');
}

function updateSearches() {
    const s=cfg.searches||[]; document.getElementById('search-count').textContent=s.length;
    const c=document.getElementById('search-list');
    if(!s.length){c.innerHTML='<p style="padding:24px;color:var(--text-dimmer)">Aucune recherche.</p>';return;}
    const avgs=cfg._averages||{};
    c.innerHTML = s.map(sq=>{
        const a=avgs[sq.query]; const at=a?`moy: ${a.toFixed(2)}€`:'en attente...';
        return `<div class="search-item"><div><span class="query">${sq.query}</span> <span class="avg">— ${at}</span></div>
        <button class="btn btn-danger btn-sm" onclick="removeSearch('${sq.query.replace(/'/g,"\\'")}')">✕</button></div>`;
    }).join('');
}

async function addSearch() {
    const i=document.getElementById('new-search'), q=i.value.trim().toLowerCase();
    if(!q)return;
    try {
        const r=await fetch('/api/searches/add',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:q})});
        const d=await r.json();
        if(d.ok){toast('✅ '+q+' ajouté');i.value='';fetchData();}else{toast('❌ '+(d.error||'Erreur'));}
    }catch(e){toast('❌ Erreur réseau');}
}
async function removeSearch(q) {
    if(!confirm('Supprimer "'+q+'" ?'))return;
    try {
        const r=await fetch('/api/searches/remove',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:q})});
        const d=await r.json();
        if(d.ok){toast('🗑️ Supprimé');fetchData();}else{toast('❌ '+(d.error||'Erreur'));}
    }catch(e){toast('❌ Erreur réseau');}
}

function updateSettings() {
    // Use user settings if available, fallback to global
    const us = cfg._user_settings || {};
    const effectiveThreshold = us.deal_threshold_percent || cfg.deal_threshold_percent || 75;
    const effectiveConditions = us.accepted_conditions || cfg.accepted_conditions || [];
    const effectiveSizes = (us.accepted_sizes || cfg.accepted_sizes || []).map(s=>s.toUpperCase());

    const sl=document.getElementById('threshold-slider');
    if(!sl.dataset.t){sl.value=effectiveThreshold;document.getElementById('threshold-val').textContent=sl.value+'%';sl.oninput=function(){document.getElementById('threshold-val').textContent=this.value+'%';this.dataset.t='1';};}

    // Admin-only settings
    const sp=document.getElementById('suspicious-price');
    const iv=document.getElementById('interval-input');
    const adminSection=document.getElementById('admin-settings');
    if(isAdmin) {
        adminSection.style.display='block';
        if(!sp.dataset.t){sp.value=cfg.suspicious_price_euros||3;sp.onchange=function(){this.dataset.t='1';};}
        if(!iv.dataset.t){iv.value=cfg.check_interval_seconds||90;iv.onchange=function(){this.dataset.t='1';};}
    } else {
        adminSection.style.display='none';
    }

    const cg=document.getElementById('conditions-group');
    cg.innerHTML=Object.entries(CONDS).map(([k,l])=>`<div class="chip ${effectiveConditions.includes(k)?'active':''}" onclick="this.classList.toggle('active')" data-value="${k}">${l}</div>`).join('');

    document.getElementById('sizes-clothes').innerHTML=CLOTHES.map(s=>`<div class="chip ${effectiveSizes.includes(s)?'active':''}" onclick="this.classList.toggle('active')" data-value="${s}">${s}</div>`).join('');
    document.getElementById('sizes-shoes').innerHTML=SHOES.map(s=>`<div class="chip ${effectiveSizes.includes(s)?'active':''}" onclick="this.classList.toggle('active')" data-value="${s}">${s}</div>`).join('');

    // Settings page title
    document.getElementById('settings-title').textContent = isAdmin ? '⚙️ Paramètres globaux + perso' : '⚙️ Mes paramètres';
}

function addCustomSize() {
    const i=document.getElementById('custom-size'),v=i.value.trim().toUpperCase();
    if(!v)return;
    const g=document.getElementById('sizes-shoes');
    for(const c of g.querySelectorAll('.chip')){if(c.dataset.value===v){c.classList.add('active');i.value='';return;}}
    const chip=document.createElement('div');chip.className='chip active';chip.dataset.value=v;chip.textContent=v;
    chip.onclick=function(){this.classList.toggle('active');};g.appendChild(chip);i.value='';
}

async function saveSettings() {
    const conds=[...document.querySelectorAll('#conditions-group .chip.active')].map(c=>c.dataset.value);
    const sizes=[
        ...[...document.querySelectorAll('#sizes-clothes .chip.active')].map(c=>c.dataset.value),
        ...[...document.querySelectorAll('#sizes-shoes .chip.active')].map(c=>c.dataset.value),
    ];
    const s={
        deal_threshold_percent:parseInt(document.getElementById('threshold-slider').value),
        accepted_conditions:conds, accepted_sizes:sizes,
    };
    // Admin-only global settings
    if(isAdmin) {
        s.suspicious_price_euros=parseInt(document.getElementById('suspicious-price').value);
        s.check_interval_seconds=parseInt(document.getElementById('interval-input').value);
    }
    try {
        const r=await fetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(s)});
        const d=await r.json();
        if(d.ok){toast('💾 Sauvegardé !');
            document.getElementById('threshold-slider').dataset.t='';
            if(isAdmin){document.getElementById('suspicious-price').dataset.t='';document.getElementById('interval-input').dataset.t='';}
            fetchData();
        }else{toast('❌ '+(d.error||'Erreur'));}
    }catch(e){toast('❌ Erreur réseau');}
}

fetchData(); setInterval(fetchData,3000);