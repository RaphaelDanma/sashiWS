function switchForm(event, name) {
    document.querySelectorAll('.form-page').forEach(p=>p.classList.remove('active'));
    document.querySelectorAll('.ltab').forEach(t=>t.classList.remove('active'));
    document.getElementById('form-'+name).classList.add('active');

    event.target.classList.add('active');
    hideMsg();
}
function showError(m) {
    const e=document.getElementById('error');
    e.textContent=m;
    e.style.display='block';
    
    document.getElementById('success').style.display='none';

}

function showSuccess(m) {
    const e=document.getElementById('success');
    e.textContent=m; e.style.display='block';
    document.getElementById('error').style.display='none';
}

function hideMsg() {
    document.getElementById('error').style.display='none';
    document.getElementById('success').style.display='none';
}

async function doLogin() {
    const user=document.getElementById('login-user').value.trim();
    const pass=document.getElementById('login-pass').value;
    if(!user||!pass){showError('Remplis tous les champs');return;}
    try {
        const r=await fetch('/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:user,password:pass})});
        const d=await r.json();
        if(d.ok) { window.location.href='/'; } else { showError(d.error||'Identifiants incorrects'); }
    } catch(e) { showError('Erreur réseau'); }
}

async function doRegister() {
    const user=document.getElementById('reg-user').value.trim();
    const pass=document.getElementById('reg-pass').value;
    if(!user||!pass){showError('Remplis tous les champs');return;}
    try {
        const r=await fetch('/auth/register',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:user,password:pass})});
        const d=await r.json();
        if(d.ok) { showSuccess('Compte créé ! Tu peux te connecter.'); switchForm('login'); } else { showError(d.error||'Erreur'); }
    } catch(e) { showError('Erreur réseau'); }
}


