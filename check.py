"""Surveille la billetterie officielle du Saut Hermès 2027 et envoie une
notification push (ntfy) quand le message « billetterie complète » disparaît,
c'est-à-dire quand des billets sont de nouveau en vente (revente officielle).

Variables d'environnement :
  NTFY_TOPIC   nom du canal ntfy (obligatoire)
  CHROME_PATH  chemin vers Chrome/Chromium (optionnel)
  STATE_FILE   fichier où garder le dernier état (défaut : status.txt)
"""
import asyncio
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone

from playwright.async_api import async_playwright

WIDGET_URL = "https://widget.weezevent.com/ticket/423da411-3492-4da4-8375-18dbe4cfe5f6?locale=fr-fr"
SHOP_URL = "https://billetterie2027.sauthermes.com/fr/"
SOLD_OUT_MARKER = "billetterie est désormais complète"

TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
CHROME = os.environ.get("CHROME_PATH") or None
STATE_FILE = os.environ.get("STATE_FILE", "status.txt")


def notify(title: str, message: str, priority: int = 5, tags=("horse", "ticket")) -> None:
    """Priorité ntfy : 5 = urgente, 3 = normale, 2 = basse."""
    if not TOPIC:
        print("NTFY_TOPIC manquant : pas de notification envoyée")
        return
    payload = {
        "topic": TOPIC,
        "title": title,
        "message": message,
        "priority": priority,
        "tags": list(tags),
        "click": SHOP_URL,
    }
    req = urllib.request.Request(
        "https://ntfy.sh/",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(req, timeout=20).read()


async def read_widget() -> str:
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = await browser.new_page(locale="fr-FR")
        await page.goto(WIDGET_URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(4000)
        text = (await page.inner_text("body")).strip()
        await browser.close()
        return text


def load_state() -> str:
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return f.readline().strip()
    except FileNotFoundError:
        return ""


def save_state(state: str) -> None:
    week = datetime.now(timezone.utc).strftime("%G-W%V")
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        # La semaine en 2e ligne fait un commit hebdomadaire, ce qui empêche
        # GitHub de désactiver la tâche planifiée après 60 jours sans activité.
        f.write(f"{state}\n{week}\n")


def main() -> int:
    if "--test" in sys.argv:
        notify("Test Saut Hermès", "Les alertes arrivent bien sur ton téléphone.", priority=3, tags=("white_check_mark",))
        print("Notification de test envoyée")
        return 0

    previous = load_state()
    try:
        text = asyncio.run(read_widget())
    except Exception as exc:  # page indisponible : on ne crie pas au loup
        print(f"Lecture impossible : {exc}")
        return 0

    if not text:
        print("Page vide, on réessaiera au prochain passage")
        return 0

    state = "complet" if SOLD_OUT_MARKER in text.lower() else "dispo"
    print(f"État : {state} (précédent : {previous or 'inconnu'})")
    print(text[:500])

    if state == "dispo" and previous != "dispo":
        extrait = " ".join(text.split())[:300]
        notify(
            "🎟️ Places dispo au Saut Hermès !",
            f"La billetterie n'est plus complète. Fonce : {SHOP_URL}\n\n{extrait}",
        )
    elif state == "complet" and previous == "dispo":
        notify("Saut Hermès : de nouveau complet", "Les places remises en vente sont reparties.", priority=2, tags=("x",))

    save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
