import discord
from discord.ext import commands, tasks
import requests
import asyncio
import json
import os
import re
import random
import time
import hashlib
import threading
from datetime import datetime
from flask import Flask, jsonify, render_template, request as flask_request, session, redirect

# ============================================================
# CHARGEMENT CONFIG
# ============================================================

# Config_path = joining this 2 path, root/ + config.json 
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data") # same here but with a data folder this time
os.makedirs(DATA_DIR, exist_ok=True) # make dir if not exit ? 

def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=4, ensure_ascii=False)

CONFIG = load_config()

# ============================================================
# CONSTANTES VINTED
# ============================================================

CONDITION_MAP = {
    "new_with_tags": "Neuf avec étiquette",
    "new_without_tags": "Neuf sans étiquette",
    "very_good": "Très bon état",
    "good": "Bon état",
    "satisfactory": "Satisfaisant",
}

COMMON_SIZES = [
    "XXS", "XS", "S", "M", "L", "XL", "XXL", "XXXL",
    "34", "35", "36", "37", "38", "39", "40", "41", "42",
    "43", "44", "45", "46", "47", "48",
    "24", "25", "26", "27", "28", "29", "30", "31", "32", "33",
]

# ============================================================
# DATA STORE (persistant JSON)
# ============================================================

class DataStore:
    def __init__(self):
        self._lock = threading.Lock()
        self.averages = {}
        self.price_data = {}
        self.deals = []
        self.stats = {
            "total_scans": 0,
            "total_deals": 0,
            "filtered_negotiate": 0,
            "filtered_fake": 0,
            "filtered_condition": 0,
            "filtered_size": 0,
            "start_time": datetime.now().isoformat(),
            "last_scan": None,
        }
        self.seen_items = set()
        self._load()

    def _path(self, name):
        return os.path.join(DATA_DIR, f"{name}.json")

    def _load(self):
        try:
            with open(self._path("averages"), "r") as f:
                self.averages = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            pass
        try:
            with open(self._path("deals"), "r") as f:
                self.deals = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            pass
        try:
            with open(self._path("stats"), "r") as f:
                saved = json.load(f)
                self.stats.update(saved)
                self.stats["start_time"] = datetime.now().isoformat()
        except (FileNotFoundError, json.JSONDecodeError):
            pass

    def save(self):
        with self._lock:
            try:
                with open(self._path("averages"), "w") as f:
                    json.dump(self.averages, f, indent=2)
                with open(self._path("deals"), "w") as f:
                    json.dump(self.deals[-500:], f, indent=2, ensure_ascii=False)
                with open(self._path("stats"), "w") as f:
                    json.dump(self.stats, f, indent=2)
            except Exception as e:
                print(f"[!] Erreur sauvegarde: {e}")

    def add_deal(self, deal: dict):
        with self._lock:
            self.deals.append(deal)
            self.stats["total_deals"] += 1

    def increment_stat(self, key: str):
        with self._lock:
            self.stats[key] = self.stats.get(key, 0) + 1

    def get_dashboard_data(self):
        with self._lock:
            uptime_start = datetime.fromisoformat(self.stats["start_time"])
            uptime = str(datetime.now() - uptime_start).split(".")[0]
            return {
                "averages": dict(self.averages),
                "recent_deals": list(reversed(self.deals[-50:])),
                "stats": dict(self.stats),
                "uptime": uptime,
                "searches_count": len(CONFIG.get("searches", [])),
                "total_seen": len(self.seen_items),
            }

STORE = DataStore()

# ============================================================
# SYSTÈME DE COMPTES UTILISATEURS
# ============================================================

class UserStore:
    """Gestion des utilisateurs avec stockage JSON."""

    def __init__(self):
        self._lock = threading.Lock()
        self._path = os.path.join(DATA_DIR, "users.json")
        self.users = {}
        self._load()
        # Crée le compte admin par défaut si aucun user
        if not self.users:
            self.register("sashi", "admin", is_admin=True)

    def _load(self):
        try:
            with open(self._path, "r") as f:
                self.users = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            pass

    def _save(self):
        with self._lock:
            with open(self._path, "w") as f:
                json.dump(self.users, f, indent=2, ensure_ascii=False)

    def _hash_pw(self, password):
        return hashlib.sha256(password.encode()).hexdigest()

    def register(self, username, password, is_admin=False):
        username = username.strip().lower()
        if username in self.users:
            return False, "Ce pseudo est déjà pris"
        if len(username) < 3:
            return False, "Pseudo trop court (min 3 caractères)"
        if len(password) < 4:
            return False, "Mot de passe trop court (min 4 caractères)"

        self.users[username] = {
            "password": self._hash_pw(password),
            "is_admin": is_admin,
            "created": datetime.now().isoformat(),
            "settings": {
                "deal_threshold_percent": CONFIG.get("deal_threshold_percent", 75),
                "accepted_conditions": list(CONFIG.get("accepted_conditions", [])),
                "accepted_sizes": list(CONFIG.get("accepted_sizes", [])),
            }
        }
        self._save()
        print(f"[*] 👤 Nouveau compte: {username} {'(admin)' if is_admin else ''}")
        return True, "OK"

    def login(self, username, password):
        username = username.strip().lower()
        user = self.users.get(username)
        if not user:
            return False
        return user["password"] == self._hash_pw(password)

    def get_user(self, username):
        return self.users.get(username.strip().lower())

    def get_user_settings(self, username):
        user = self.get_user(username)
        if not user:
            return {}
        return user.get("settings", {})

    def update_user_settings(self, username, settings):
        username = username.strip().lower()
        if username not in self.users:
            return False
        self.users[username]["settings"] = settings
        self._save()
        return True

    def is_admin(self, username):
        user = self.get_user(username)
        return user.get("is_admin", False) if user else False

    def list_users(self):
        return {u: {"is_admin": d["is_admin"], "created": d["created"]} for u, d in self.users.items()}

    def delete_user(self, username):
        username = username.strip().lower()
        if username in self.users:
            del self.users[username]
            self._save()
            return True
        return False

USERS = UserStore()

# ============================================================
# FILTRES ANTI-ARNAQUE
# ============================================================

NEGOTIATE_KEYWORDS = [
    r"prix.{0,5}n[eé]go", r"n[eé]gociable", r"faire.{0,5}offre", r"faites.{0,5}offre",
    r"offre.{0,5}raisonnable", r"ouvert.{0,5}aux.{0,5}offres", r"propose.{0,5}ton.{0,5}prix",
    r"prix.{0,5}[aà].{0,5}d[eé]battre", r"[aà].{0,5}d[eé]battre", r"envoy[eé].{0,5}offre",
    r"mp.{0,5}pour.{0,5}prix", r"dm.{0,5}pour.{0,5}prix", r"meilleure.{0,5}offre",
    r"make.{0,5}offer", r"open.{0,5}to.{0,5}offers", r"price.{0,5}negotiable",
    r"best.{0,5}offer", r"or.{0,5}best.{0,5}offer", r"obo\b",
]

FAKE_KEYWORDS = [
    r"r[eé]plique", r"r[eé]plica", r"inspir[eé]",
    r"pas.{0,5}authenti", r"non.{0,5}authenti", r"pas.{0,5}original",
    r"non.{0,5}original", r"imit[aé]", r"contrefa[çc]", r"faux\b", r"fausse\b",
    r"copie\b", r"copi[eé]", r"batch\b", r"ua\b", r"1.{0,2}1\b",
    r"replica\b", r"rep\b", r"dupe\b", r"inspired\b", r"not.{0,5}authenti",
    r"not.{0,5}original", r"fake\b", r"counterfeit", r"knockoff",
    r"fantasy.{0,5}piece", r"budget.{0,5}batch", r"dhgate", r"aliexpress",
]

_NEGOTIATE_RE = [re.compile(kw, re.IGNORECASE) for kw in NEGOTIATE_KEYWORDS]
_FAKE_RE = [re.compile(kw, re.IGNORECASE) for kw in FAKE_KEYWORDS]

def check_text_filters(title, description=""):
    combined = f"{title} {description}".lower()
    for p in _NEGOTIATE_RE:
        m = p.search(combined)
        if m:
            return {"passed": False, "reason": "negotiate", "match": m.group()}
    for p in _FAKE_RE:
        m = p.search(combined)
        if m:
            return {"passed": False, "reason": "fake", "match": m.group()}
    return {"passed": True, "reason": "ok", "match": ""}

def check_condition_filter(item):
    """Vérifie si l'état de l'article est accepté."""
    accepted = CONFIG.get("accepted_conditions", [])
    if not accepted:
        return True  # Pas de filtre = tout accepté
    status = item.get("status", "").strip()
    if not status:
        return True  # Pas de status = on laisse passer

    # Table complète : chaque clé anglaise correspond à TOUTES les variantes possibles
    ALL_VARIANTS = {
        "new_with_tags":    ["new_with_tags", "neuf avec étiquette", "neuf avec etiquette", "new with tags", "nuevo con etiqueta", "neu mit etikett"],
        "new_without_tags": ["new_without_tags", "neuf sans étiquette", "neuf sans etiquette", "new without tags", "nuevo sin etiqueta", "neu ohne etikett"],
        "very_good":        ["very_good", "très bon état", "tres bon etat", "très bon", "very good", "muy bueno", "sehr gut"],
        "good":             ["good", "bon état", "bon etat", "bon", "bueno", "gut"],
        "satisfactory":     ["satisfactory", "satisfaisant", "acceptable", "aceptable", "befriedigend"],
    }

    # Trouve à quelle clé anglaise correspond le status de l'article
    status_lower = status.lower()
    item_key = None
    for key, variants in ALL_VARIANTS.items():
        if status_lower in variants:
            item_key = key
            break

    # Si on a pas trouvé de correspondance exacte, essaie un match partiel
    if item_key is None:
        for key, variants in ALL_VARIANTS.items():
            for v in variants:
                if v in status_lower or status_lower in v:
                    item_key = key
                    break
            if item_key:
                break

    # Si toujours pas trouvé, on laisse passer
    if item_key is None:
        return True

    # Vérifie si la clé anglaise est dans les acceptés
    accepted_lower = [a.lower().strip() for a in accepted]
    return item_key in accepted_lower

def check_size_filter(item):
    """Vérifie si la taille est acceptée."""
    accepted = CONFIG.get("accepted_sizes", [])
    if not accepted:
        return True  # Pas de filtre = toutes tailles
    size = str(item.get("size_title", "")).strip().upper()
    return any(s.strip().upper() in size for s in accepted)


# ============================================================
# VINTED API
# ============================================================

class VintedAPI:
    def __init__(self):
        self.session = requests.Session()
        self.cookies_valid = False
        self.domain = CONFIG["vinted_domain"]
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": f"https://{self.domain}/",
            "Origin": f"https://{self.domain}",
        })

    def refresh_cookies(self):
        try:
            resp = self.session.get(f"https://{self.domain}/", allow_redirects=True, timeout=15)
            self.cookies_valid = resp.status_code == 200
            return self.cookies_valid
        except:
            self.cookies_valid = False
            return False

    def search(self, query, page=1):
        if not self.cookies_valid and not self.refresh_cookies():
            return []
        params = {"search_text": query, "order": "newest_first", "per_page": 20, "page": page}
        for attempt in range(3):
            try:
                resp = self.session.get(f"https://{self.domain}/api/v2/catalog/items", params=params, timeout=15)
                if resp.status_code == 401:
                    self.cookies_valid = False
                    return []
                if resp.status_code == 429:
                    time.sleep(30 * (attempt + 1))
                    continue
                if resp.status_code == 200:
                    return resp.json().get("items", [])
                return []
            except:
                return []
        return []

    def search_pages(self, query, pages=5):
        all_items = []
        for page in range(1, pages + 1):
            items = self.search(query, page=page)
            if not items:
                break
            all_items.extend(items)
            if page < pages:
                time.sleep(random.uniform(2, 4))
        return all_items

    def fetch_item_details(self, item_id):
        if not self.cookies_valid:
            self.refresh_cookies()
        try:
            resp = self.session.get(f"https://{self.domain}/api/v2/items/{item_id}", timeout=15)
            if resp.status_code == 200:
                return resp.json().get("item", {})
            if resp.status_code == 429:
                time.sleep(10)
            return {}
        except:
            return {}

    @staticmethod
    def extract_price(item):
        price = item.get("price", 0)
        if isinstance(price, dict):
            return float(price.get("amount", 0))
        try:
            return float(price)
        except:
            return 0.0

    @staticmethod
    def get_seller_rating(item, details=None):
        user = (details or {}).get("user", item.get("user", {}))
        reputation = None
        count = 0
        for f in ["feedback_reputation", "reputation"]:
            v = user.get(f)
            if v is not None and v != 0:
                reputation = v
                break
        for f in ["feedback_count", "positive_feedback_count", "given_item_count"]:
            v = user.get(f)
            if isinstance(v, (int, float)) and v > 0:
                count = int(v)
                break
        if reputation is not None:
            stars = round(reputation * 5, 1) if isinstance(reputation, float) and reputation <= 1.0 else round(float(reputation), 1)
            text = f"{'⭐' * int(min(stars, 5))} {stars}/5"
            if count > 0:
                text += f" ({count} avis)"
        else:
            stars = 0
            text = f"Nouveau vendeur ({count} avis)" if count > 0 else "Nouveau vendeur"
        return {"stars": stars, "count": count, "text": text}

VINTED = VintedAPI()

# ============================================================
# PRICE ANALYSIS
# ============================================================

def register_prices(query, items):
    if query not in STORE.price_data:
        STORE.price_data[query] = []
    for item in items:
        price = VintedAPI.extract_price(item)
        if price > 0:
            STORE.price_data[query].append(price)
    prices = STORE.price_data[query]
    min_items = CONFIG.get("min_items_for_average", 30)
    if len(prices) >= min_items:
        sorted_p = sorted(prices)
        n = len(sorted_p)
        median = (sorted_p[n//2 - 1] + sorted_p[n//2]) / 2 if n % 2 == 0 else sorted_p[n//2]
        avg = sum(prices) / len(prices)
        STORE.averages[query] = round((avg + median) / 2, 2)

def check_deal(query, price):
    avg = STORE.averages.get(query, 0)
    threshold = CONFIG.get("deal_threshold_percent", 75)
    suspicious = CONFIG.get("suspicious_price_euros", 3)
    if avg <= 0 or price <= 0:
        return {"is_deal": False, "reason": "no_data"}
    discount = round(((avg - price) / avg) * 100, 1)
    if price <= suspicious:
        return {"is_deal": True, "reason": "suspicious", "discount_pct": discount, "avg_price": avg, "label": "⚠️ PRIX SUSPECT", "color": 0xFF0000}
    if discount >= threshold:
        if discount >= 90:
            label, color = "🔥🔥🔥 ERREUR DE PRIX ?!", 0xFF0000
        elif discount >= 85:
            label, color = "🔥🔥 DEAL INSANE", 0xFF6600
        else:
            label, color = "🔥 BONNE AFFAIRE", 0x00CC00
        return {"is_deal": True, "reason": "deal", "discount_pct": discount, "avg_price": avg, "label": label, "color": color}
    return {"is_deal": False, "discount_pct": discount, "avg_price": avg}

# ============================================================
# DISCORD BOT
# ============================================================

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)
CHANNEL_ID = CONFIG.get("discord_channel_id", 0)

async def send_deal_embed(channel, item, query, deal_info, seller_rating):
    item_id = item.get("id", "N/A")
    title = item.get("title", "Sans titre")
    price = VintedAPI.extract_price(item)
    brand = item.get("brand_title", "Sans marque")
    size = item.get("size_title", "N/A")
    condition = item.get("status", "N/A")
    url = item.get("url", f"https://{VINTED.domain}/items/{item_id}")
    photo_url = item.get("photo", {}).get("url", "")
    seller_name = item.get("user", {}).get("login", "Inconnu")

    embed = discord.Embed(
        title=f"{deal_info['label']} — {title}",
        url=url if url.startswith("http") else f"https://{VINTED.domain}{url}",
        color=deal_info.get("color", 0x09B1BA),
        timestamp=datetime.utcnow(),
    )
    if photo_url:
        embed.set_thumbnail(url=photo_url)
    embed.add_field(name="💰 Prix", value=f"{price:.2f} €", inline=True)
    embed.add_field(name="📊 Prix moyen", value=f"{deal_info['avg_price']:.2f} €", inline=True)
    embed.add_field(name="📉 Réduction", value=f"-{deal_info['discount_pct']}%", inline=True)
    embed.add_field(name="🏷️ Marque", value=brand, inline=True)
    embed.add_field(name="📏 Taille", value=str(size), inline=True)
    embed.add_field(name="📦 État", value=CONDITION_MAP.get(condition, condition), inline=True)
    embed.add_field(name="👤 Vendeur", value=seller_name, inline=True)
    embed.add_field(name="⭐ Réputation", value=seller_rating["text"], inline=True)
    if deal_info.get("reason") == "suspicious":
        embed.add_field(name="⚠️ Attention", value="Prix anormalement bas !", inline=False)
    embed.set_footer(text=f"Recherche: {query} | ID: {item_id}")
    await channel.send(embed=embed)

@bot.command(name="help")
async def help_cmd(ctx):
    embed = discord.Embed(title="🛍️ Vinted Deal Hunter — Commandes", color=0x09B1BA)
    embed.add_field(name="!list", value="Recherches actives + prix moyens", inline=False)
    embed.add_field(name="!add <query>", value="Ajoute une recherche", inline=False)
    embed.add_field(name="!remove <query>", value="Supprime une recherche", inline=False)
    embed.add_field(name="!stats", value="Statistiques globales", inline=False)
    embed.add_field(name="!deals", value="10 derniers deals", inline=False)
    embed.add_field(name="!refresh <query>", value="Recalcule la moyenne", inline=False)
    embed.add_field(name="!dashboard", value="Lien vers le dashboard web", inline=False)
    await ctx.send(embed=embed)

@bot.command(name="list")
async def list_cmd(ctx):
    searches = CONFIG.get("searches", [])
    if not searches:
        await ctx.send("❌ Aucune recherche active.")
        return
    threshold = CONFIG.get("deal_threshold_percent", 75)
    lines = []
    for i, sq in enumerate(searches, 1):
        q = sq["query"]
        avg = STORE.averages.get(q, 0)
        if avg > 0:
            deal_price = avg * (1 - threshold / 100)
            lines.append(f"`{i}.` **{q}** — moy: {avg:.2f}€ → notif si < {deal_price:.2f}€")
        else:
            lines.append(f"`{i}.` **{q}** — ⏳ pas encore de données")
    chunks, current = [], ""
    for line in lines:
        if len(current) + len(line) + 1 > 1900:
            chunks.append(current)
            current = ""
        current += line + "\n"
    if current:
        chunks.append(current)
    for chunk in chunks:
        embed = discord.Embed(title=f"🔍 Recherches actives ({len(searches)})", description=chunk, color=0x09B1BA)
        await ctx.send(embed=embed)

@bot.command(name="add")
async def add_cmd(ctx, *, query=None):
    if not query:
        await ctx.send("❌ Usage: `!add nike air max 97`")
        return
    query = query.strip().lower()
    existing = [s["query"].lower() for s in CONFIG.get("searches", [])]
    if query in existing:
        await ctx.send(f"⚠️ **{query}** est déjà dans la liste.")
        return
    CONFIG.setdefault("searches", []).append({"query": query})
    save_config(CONFIG)
    await ctx.send(f"✅ **{query}** ajouté !")
    async def calc():
        await ctx.send(f"⏳ Calcul de la moyenne pour **{query}**...")
        items = await asyncio.to_thread(VINTED.search_pages, query, CONFIG.get("pages_for_average", 5))
        for item in items:
            STORE.seen_items.add(item.get("id"))
        register_prices(query, items)
        avg = STORE.averages.get(query, 0)
        STORE.save()
        if avg > 0:
            threshold = CONFIG.get("deal_threshold_percent", 75)
            dp = avg * (1 - threshold / 100)
            await ctx.send(f"✅ **{query}** — moy: **{avg:.2f}€** | notif si < **{dp:.2f}€**")
        else:
            await ctx.send(f"⚠️ Pas assez de données pour **{query}**")
    bot.loop.create_task(calc())

@bot.command(name="remove")
async def remove_cmd(ctx, *, query=None):
    if not query:
        await ctx.send("❌ Usage: `!remove nike air max 97`")
        return
    query = query.strip().lower()
    searches = CONFIG.get("searches", [])
    new = [s for s in searches if s["query"].lower() != query]
    if len(new) == len(searches):
        await ctx.send(f"❌ **{query}** pas trouvé. `!list` pour voir.")
        return
    CONFIG["searches"] = new
    save_config(CONFIG)
    STORE.averages.pop(query, None)
    STORE.price_data.pop(query, None)
    STORE.save()
    await ctx.send(f"🗑️ **{query}** supprimé !")

@bot.command(name="stats")
async def stats_cmd(ctx):
    data = STORE.get_dashboard_data()
    s = data["stats"]
    embed = discord.Embed(title="📊 Statistiques", color=0x09B1BA)
    embed.add_field(name="⏱️ Uptime", value=data["uptime"], inline=True)
    embed.add_field(name="🔍 Recherches", value=str(data["searches_count"]), inline=True)
    embed.add_field(name="👀 Articles vus", value=str(data["total_seen"]), inline=True)
    embed.add_field(name="🔥 Deals", value=str(s.get("total_deals", 0)), inline=True)
    embed.add_field(name="❌ Filtrés négo", value=str(s.get("filtered_negotiate", 0)), inline=True)
    embed.add_field(name="❌ Filtrés fake", value=str(s.get("filtered_fake", 0)), inline=True)
    embed.add_field(name="❌ Filtrés état", value=str(s.get("filtered_condition", 0)), inline=True)
    embed.add_field(name="❌ Filtrés taille", value=str(s.get("filtered_size", 0)), inline=True)
    embed.add_field(name="📡 Scans", value=str(s.get("total_scans", 0)), inline=True)
    await ctx.send(embed=embed)

@bot.command(name="deals")
async def deals_cmd(ctx):
    recent = list(reversed(STORE.deals[-10:]))
    if not recent:
        await ctx.send("📭 Aucun deal pour le moment.")
        return
    lines = [f"**{d.get('label','')}** {d.get('title','?')}\n└ {d.get('price','?')}€ (moy: {d.get('avg_price','?')}€, -{d.get('discount','?')}%) — {d.get('time','')}" for d in recent]
    embed = discord.Embed(title="🔥 Derniers deals", description="\n\n".join(lines), color=0x00CC00)
    await ctx.send(embed=embed)

@bot.command(name="refresh")
async def refresh_cmd(ctx, *, query=None):
    if not query:
        await ctx.send("❌ Usage: `!refresh nike dunk`")
        return
    query = query.strip().lower()
    if query not in [s["query"].lower() for s in CONFIG.get("searches", [])]:
        await ctx.send(f"❌ **{query}** pas dans la liste.")
        return
    await ctx.send(f"⏳ Recalcul pour **{query}**...")
    STORE.price_data[query] = []
    items = await asyncio.to_thread(VINTED.search_pages, query, CONFIG.get("pages_for_average", 5))
    register_prices(query, items)
    avg = STORE.averages.get(query, 0)
    STORE.save()
    if avg > 0:
        dp = avg * (1 - CONFIG.get("deal_threshold_percent", 75) / 100)
        await ctx.send(f"✅ **{query}** — moy: **{avg:.2f}€** | notif si < **{dp:.2f}€**")
    else:
        await ctx.send(f"⚠️ Pas assez de données pour **{query}**")

@bot.command(name="dashboard")
async def dashboard_cmd(ctx):
    port = CONFIG.get("dashboard_port", 8080)
    await ctx.send(f"🌐 Dashboard : **http://localhost:{port}**")

# ============================================================
# MONITOR LOOP
# ============================================================

@tasks.loop(seconds=CONFIG.get("check_interval_seconds", 90))
async def monitor_loop():
    channel = bot.get_channel(CHANNEL_ID)
    if not channel:
        return
    STORE.stats["total_scans"] += 1
    STORE.stats["last_scan"] = datetime.now().strftime("%H:%M:%S")
    now = STORE.stats["last_scan"]

    for sq in CONFIG.get("searches", []):
        query = sq["query"]
        items = await asyncio.to_thread(VINTED.search, query)
        new_items = []
        for item in items:
            iid = item.get("id")
            if iid and iid not in STORE.seen_items:
                STORE.seen_items.add(iid)
                new_items.append(item)
        register_prices(query, new_items)

        for item in new_items:
            price = VintedAPI.extract_price(item)
            deal = check_deal(query, price)

            if not deal.get("is_deal"):
                continue

            title = item.get("title", "?")
            item_id = item.get("id")

            # Filtre état
            if not check_condition_filter(item):
                STORE.increment_stat("filtered_condition")
                print(f"[{now}] ❌ [ÉTAT] '{query}' → {title} (status='{item.get('status', '?')}' | acceptés={CONFIG.get('accepted_conditions', [])})")
                continue

            # Filtre taille
            if not check_size_filter(item):
                STORE.increment_stat("filtered_size")
                print(f"[{now}] ❌ [TAILLE] '{query}' → {title} ({item.get('size_title', '?')})")
                continue

            # Filtre titre
            filt = check_text_filters(title)
            if not filt["passed"]:
                STORE.increment_stat(f"filtered_{filt['reason']}")
                print(f"[{now}] ❌ [{filt['reason'].upper()}] '{query}' → {title}")
                continue

            # Fetch détails + filtre description
            print(f"[{now}] 🔍 Vérification: {title}...")
            details = await asyncio.to_thread(VINTED.fetch_item_details, item_id)
            await asyncio.sleep(random.uniform(1, 2))

            if details:
                filt2 = check_text_filters(title, details.get("description", ""))
                if not filt2["passed"]:
                    STORE.increment_stat(f"filtered_{filt2['reason']}")
                    print(f"[{now}] ❌ [{filt2['reason'].upper()}] '{query}' → {title} (desc)")
                    continue

            rating = VintedAPI.get_seller_rating(item, details)
            print(f"[{now}] 🔥 DEAL → '{query}' : {title} à {price}€ (-{deal['discount_pct']}%)")
            await send_deal_embed(channel, item, query, deal, rating)

            STORE.add_deal({
                "title": title, "query": query, "price": price,
                "avg_price": deal["avg_price"], "discount": deal["discount_pct"],
                "label": deal["label"], "item_id": item_id,
                "time": now, "date": datetime.now().strftime("%Y-%m-%d"),
                "seller": item.get("user", {}).get("login", "?"),
                "seller_rating": rating["text"],
                "condition": CONDITION_MAP.get(item.get("status", ""), "?"),
                "size": item.get("size_title", "?"),
                "brand": item.get("brand_title", "?"),
                "photo": item.get("photo", {}).get("url", ""),
                "url": item.get("url", ""),
            })
            await asyncio.sleep(1)

        await asyncio.sleep(random.uniform(2, 5))
    STORE.save()

@monitor_loop.before_loop
async def before_monitor():
    await bot.wait_until_ready()
    channel = bot.get_channel(CHANNEL_ID)

    searches = CONFIG.get("searches", [])
    pages = CONFIG.get("pages_for_average", 5)
    threshold = CONFIG.get("deal_threshold_percent", 75)

    # Sépare les recherches avec/sans moyenne sauvegardée
    need_full = [sq for sq in searches if sq["query"] not in STORE.averages or STORE.averages[sq["query"]] <= 0]
    have_avg = [sq for sq in searches if sq["query"] in STORE.averages and STORE.averages[sq["query"]] > 0]

    if have_avg:
        print(f"\n[*] ⚡ {len(have_avg)} recherches avec moyenne sauvegardée — scan rapide (1 page)")
        if channel:
            await channel.send(f"🚀 **Démarrage rapide** — {len(have_avg)} moyennes en cache, {len(need_full)} à calculer")

        for i, sq in enumerate(have_avg):
            query = sq["query"]
            avg = STORE.averages[query]
            dp = avg * (1 - threshold / 100)

            # Scan rapide 1 page pour peupler seen_items
            items = await asyncio.to_thread(VINTED.search, query)
            for item in items:
                STORE.seen_items.add(item.get("id"))

            print(f"  ⚡ '{query}' → moy: {avg:.2f}€ | notif si < {dp:.2f}€ ({len(items)} items en cache)")
            await asyncio.sleep(random.uniform(1, 2))

    if need_full:
        print(f"\n[*] 📊 {len(need_full)} nouvelles recherches — calcul complet (100 articles)...")
        for i, sq in enumerate(need_full):
            query = sq["query"]
            print(f"  [{i+1}/{len(need_full)}] '{query}'...")
            items = await asyncio.to_thread(VINTED.search_pages, query, pages)
            for item in items:
                STORE.seen_items.add(item.get("id"))
            register_prices(query, items)
            avg = STORE.averages.get(query, 0)
            if avg > 0:
                dp = avg * (1 - threshold / 100)
                print(f"  ✅ {len(items)} items | moy: {avg:.2f}€ | notif si < {dp:.2f}€")
            else:
                print(f"  ⚠️ {len(items)} items | pas assez de données")
            await asyncio.sleep(random.uniform(3, 6))

    STORE.save()
    total = sum(1 for q in STORE.averages if STORE.averages[q] > 0)
    print(f"\n[*] ✅ Moyennes: {total}/{len(searches)} | Monitoring actif (-{threshold}%)\n")
    if channel:
        await channel.send(f"✅ **{total}/{len(searches)}** moyennes calculées. Monitoring actif (seuil: -{threshold}%) !")

# ============================================================
# WEB DASHBOARD + CONFIG PANEL
# ============================================================

app = Flask(__name__)
app.secret_key = os.urandom(24).hex()


def require_auth(f):
    """Décorateur pour protéger les routes."""
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if "username" not in session:
            if flask_request.is_json or flask_request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Non connecté"}), 401
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated

@app.route("/login")
def login_page():
    if "username" in session:
        return redirect("/")
    return render_template("index.html")

@app.route("/auth/login", methods=["POST"])
def auth_login():
    data = flask_request.get_json()
    username = data.get("username", "")
    password = data.get("password", "")
    if USERS.login(username, password):
        session["username"] = username.strip().lower()
        print(f"[*] 🔑 Connexion: {username}")
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Pseudo ou mot de passe incorrect"}), 401

@app.route("/auth/register", methods=["POST"])
def auth_register():
    data = flask_request.get_json()
    username = data.get("username", "")
    password = data.get("password", "")
    ok, msg = USERS.register(username, password)
    if ok:
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": msg}), 400

@app.route("/auth/logout")
def auth_logout():
    user = session.pop("username", "?")
    print(f"[*] 🔒 Déconnexion: {user}")
    return redirect("/login")


@app.route("/")
@require_auth
def dashboard_index():
    return render_template("dashboard.html")

@app.route("/api/data")
@require_auth
def api_data():
    data = STORE.get_dashboard_data()
    data["username"] = session.get("username", "?")
    data["is_admin"] = USERS.is_admin(session.get("username", ""))
    return jsonify(data)

@app.route("/api/config", methods=["GET"])
@require_auth
def api_config_get():
    username = session.get("username", "")
    cfg = dict(CONFIG)
    cfg["_averages"] = dict(STORE.averages)
    cfg.pop("discord_bot_token", None)
    # Injecte les settings perso de l'utilisateur
    user_settings = USERS.get_user_settings(username)
    if user_settings:
        cfg["_user_settings"] = user_settings
    cfg["_username"] = username
    cfg["_is_admin"] = USERS.is_admin(username)
    return jsonify(cfg)

@app.route("/api/config", methods=["POST"])
@require_auth
def api_config_post():
    try:
        username = session.get("username", "")
        data = flask_request.get_json()
        user_keys = ["deal_threshold_percent", "accepted_conditions", "accepted_sizes"]

        # Sauvegarde les settings perso de l'utilisateur
        user_settings = USERS.get_user_settings(username) or {}
        for key in user_keys:
            if key in data:
                user_settings[key] = data[key]
        USERS.update_user_settings(username, user_settings)

        # Si admin, met aussi à jour le config global
        if USERS.is_admin(username):
            admin_keys = ["deal_threshold_percent", "suspicious_price_euros", "check_interval_seconds", "accepted_conditions", "accepted_sizes"]
            for key in admin_keys:
                if key in data:
                    CONFIG[key] = data[key]
            save_config(CONFIG)
            print(f"[*] ⚙️ Config GLOBALE mise à jour par {username}")
        else:
            print(f"[*] ⚙️ Settings perso mis à jour pour {username}")

        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400

@app.route("/api/searches/add", methods=["POST"])
@require_auth
def api_search_add():
    try:
        username = session.get("username", "")
        if not USERS.is_admin(username):
            return jsonify({"ok": False, "error": "Seul l'admin peut ajouter des recherches"}), 403
        data = flask_request.get_json()
        query = data.get("query", "").strip().lower()
        if not query:
            return jsonify({"ok": False, "error": "Query vide"}), 400
        existing = [s["query"].lower() for s in CONFIG.get("searches", [])]
        if query in existing:
            return jsonify({"ok": False, "error": "Déjà dans la liste"}), 400
        CONFIG.setdefault("searches", []).append({"query": query})
        save_config(CONFIG)
        print(f"[*] ➕ Recherche ajoutée par {username}: {query}")
        def calc_avg():
            items = VINTED.search_pages(query, CONFIG.get("pages_for_average", 5))
            for item in items:
                STORE.seen_items.add(item.get("id"))
            register_prices(query, items)
            STORE.save()
            avg = STORE.averages.get(query, 0)
            print(f"  ✅ '{query}' — moy: {avg:.2f}€ ({len(items)} items)")
        threading.Thread(target=calc_avg, daemon=True).start()
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400

@app.route("/api/searches/remove", methods=["POST"])
@require_auth
def api_search_remove():
    try:
        username = session.get("username", "")
        if not USERS.is_admin(username):
            return jsonify({"ok": False, "error": "Seul l'admin peut supprimer des recherches"}), 403
        data = flask_request.get_json()
        query = data.get("query", "").strip().lower()
        searches = CONFIG.get("searches", [])
        new = [s for s in searches if s["query"].lower() != query]
        if len(new) == len(searches):
            return jsonify({"ok": False, "error": "Pas trouvé"}), 404
        CONFIG["searches"] = new
        save_config(CONFIG)
        STORE.averages.pop(query, None)
        STORE.price_data.pop(query, None)
        STORE.save()
        print(f"[*] ➖ Recherche supprimée par {username}: {query}")
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400

@app.route("/api/users", methods=["GET"])
@require_auth
def api_users():
    username = session.get("username", "")
    if not USERS.is_admin(username):
        return jsonify({"ok": False, "error": "Admin only"}), 403
    return jsonify(USERS.list_users())

@app.route("/api/users/delete", methods=["POST"])
@require_auth
def api_users_delete():
    username = session.get("username", "")
    if not USERS.is_admin(username):
        return jsonify({"ok": False, "error": "Admin only"}), 403
    data = flask_request.get_json()
    target = data.get("username", "")
    if target == username:
        return jsonify({"ok": False, "error": "Tu peux pas te supprimer toi-même"}), 400
    if USERS.delete_user(target):
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Utilisateur pas trouvé"}), 404

def run_dashboard():
    port = CONFIG.get("dashboard_port", 8080)
    print(f"[*] 🌐 Dashboard: http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)

# ============================================================
# MAIN
# ============================================================

@bot.event
async def on_ready():
    print(f"\n{'='*50}")
    print(f"  VINTED DEAL HUNTER v2.1 — by Sashi")
    print(f"{'='*50}")
    print(f"  Bot Discord     : {bot.user}")
    print(f"  Channel ID      : {CHANNEL_ID}")
    print(f"  Recherches      : {len(CONFIG.get('searches', []))}")
    print(f"  Seuil deal      : -{CONFIG.get('deal_threshold_percent', 75)}%")
    print(f"  Conditions      : {', '.join(CONFIG.get('accepted_conditions', ['toutes']))}")
    print(f"  Tailles         : {', '.join(CONFIG.get('accepted_sizes', [])) or 'toutes'}")
    if CONFIG.get("dashboard_enabled"):
        print(f"  Dashboard       : http://localhost:{CONFIG.get('dashboard_port', 8080)}")
    print(f"{'='*50}\n")
    monitor_loop.start()

def main():
    if CONFIG.get("dashboard_enabled", True):
        threading.Thread(target=run_dashboard, daemon=True).start()

    token = CONFIG.get("discord_bot_token", "")
    if not token or token == "COLLE_TON_BOT_TOKEN_ICI":
        print("=" * 50)
        print("  ❌ Token Discord manquant !")
        print("=" * 50)
        print("\n  1. https://discord.com/developers/applications")
        print("  2. Crée app → Bot → Copie token")
        print("  3. Active 'Message Content Intent'")
        print("  4. Colle dans config.json → discord_bot_token")
        print("  5. Mets l'ID channel dans discord_channel_id\n")
        input("  Entrée pour quitter...")
        return

    if CHANNEL_ID == 0:
        print("⚠️  discord_channel_id est à 0 dans config.json !\n")

    bot.run(token)

if __name__ == "__main__":
    main()
