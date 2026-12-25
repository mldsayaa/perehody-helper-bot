
import os
from datetime import datetime, timezone

import requests
from flask import Flask, abort, redirect

app = Flask(__name__)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")


def supabase_headers():
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }


@app.route("/")
def home():
    return "Переходник взаимопомощи работает! ❤️"


@app.route("/go/<token>")
def go_to_market(token):
    if not SUPABASE_URL or not SUPABASE_KEY:
        abort(503, "База данных пока не подключена")

    try:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/redirect_links",
            headers=supabase_headers(),
            params={
                "token": f"eq.{token}",
                "select": "destination_url,campaign_id,visitor_id",
            },
            timeout=10,
        )
        response.raise_for_status()
        links = response.json()

        if not links:
            abort(404, "Ссылка не найдена")

        item = links[0]

        click = {
            "campaign_id": item["campaign_id"],
            "visitor_id": item["visitor_id"],
            "clicked_at": datetime.now(timezone.utc).isoformat(),
        }

        requests.post(
            f"{SUPABASE_URL}/rest/v1/clicks",
            headers={
                **supabase_headers(),
                "Prefer": "resolution=ignore-duplicates,return=minimal",
            },
            params={
                "on_conflict": "campaign_id,visitor_id",
            },
            json=click,
            timeout=10,
        ).raise_for_status()

        return redirect(item["destination_url"], code=302)

    except requests.RequestException as error:
        app.logger.exception("Ошибка переходника: %s", error)
        abort(503, "Не удалось записать переход. Попробуй ещё раз.")


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 10000))
    )
