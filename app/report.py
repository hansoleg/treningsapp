"""Ukesbrevet: en oppsummering av forrige uke, sendt på e-post mandag morgen.

Brevet lages ved å kjøre den samme agent-løkka som chatten, med en fast bestilling
som melding, så AI-en kan slå opp data med verktøyene. Det endrer ikke planen – det
gjør den ukentlige oppfølgingen i chatten (chat.CHECKIN_PROMPT). Brevet lagres i en
egen samtale som ikke vises i chatten, så en pågående samtale ikke blir avbrutt.

E-post sendes via SMTP. Med iCloud: SMTP_USER = iCloud-adressen din,
SMTP_PASSWORD = et app-spesifikt passord fra account.apple.com.
"""

import html
import logging
import os
import re
import smtplib
import ssl
from datetime import datetime, timedelta
from email.message import EmailMessage

from . import chat, db

log = logging.getLogger("uvicorn.error")

REPORT_PROMPT = """Det er mandag morgen. Lag ukesbrevet mitt: en oppsummering av forrige uke \
({prev_from} til {prev_to}). Ikke endre planen og ikke lagre noe – bare les (get_plan med week_start \
{prev_from}, get_sessions, get_exercise_history ved behov).
1. Hva jeg gjorde mot planen: økter, tid, og hva som ble hoppet over eller endret.
2. Belastning (totalt og fingre) og progresjon eller høydepunkter (nye pers, tester, grader).
3. Kort status mot målene mine.
Svar med selve brevet: korte avsnitt med overskrift i **fet** skrift, maks ca. 250 ord, og avslutt \
med én ting jeg skal ta med meg inn i uka."""

# Samtaler med denne "versjonen" er ukesbrev: de vises ikke i chatten (se db.latest_conversation).
REPORT_CONVERSATION = "ukesbrev"


def generate_and_send(force: bool = False) -> dict:
    """Lager og sender rapporten for inneværende uke. Trygg å kalle flere ganger:
    er den allerede sendt, skjer ingenting (med mindre force=True)."""
    today = datetime.now(chat.TZ).date()
    monday = chat.week_start(today)
    key = monday.isoformat()

    existing = db.get_report(key)
    if existing and existing["sent_at"] and not force:
        return {"status": "allerede sendt", "week_start": key}

    prompt = REPORT_PROMPT.format(
        prev_from=(monday - timedelta(days=7)).isoformat(),
        prev_to=(monday - timedelta(days=1)).isoformat(),
    )
    result = chat.run_agent(db.new_conversation(REPORT_CONVERSATION), prompt, show_user=False)
    body = "\n\n".join(i["text"] for i in result["items"] if i["kind"] == "assistant").strip()
    if not body:
        raise RuntimeError("AI-en ga ingen rapporttekst")
    db.save_report(key, body)

    if not os.environ.get("SMTP_USER"):
        log.warning("SMTP er ikke satt opp – rapporten ble laget, men ikke sendt")
        return {"status": "laget, ikke sendt (mangler SMTP)", "week_start": key, "body": body}

    send_email(f"Ukesbrev – uke {monday.isocalendar().week}", body, db.get_user(db.uid())["email"])
    db.mark_report_sent(key)
    log.info("Ukesrapport for %s sendt", key)
    return {"status": "sendt", "week_start": key, "body": body}


def send_email(subject: str, text: str, to: str) -> None:
    """Sendes fra eierens iCloud-konto (SMTP_USER) til brukerens e-post."""
    # .strip(): fjerner mellomrom/linjeskift som lett følger med når man limer inn i terminalen
    user = os.environ["SMTP_USER"].strip()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"Treningslogg <{user}>"
    msg["To"] = to
    msg.set_content(text)  # ren tekst for e-postklienter som ikke viser HTML
    msg.add_alternative(to_html(text), subtype="html")
    host = os.environ.get("SMTP_HOST", "smtp.mail.me.com")
    with smtplib.SMTP(host, 587, timeout=30) as smtp:
        smtp.starttls(context=ssl.create_default_context())  # krypter forbindelsen
        smtp.login(user, os.environ["SMTP_PASSWORD"].strip())
        smtp.send_message(msg)


def to_html(text: str) -> str:
    """Minimal markdown -> HTML (avsnitt, punktlister, **fet**), samme som i appen."""
    def inline(s: str) -> str:
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(s))

    blocks = []
    for block in re.split(r"\n{2,}", text.strip()):
        lines = block.split("\n")
        bullets = [l for l in lines if re.match(r"\s*[-*•] ", l)]
        if bullets and len(bullets) == len(lines):
            items = "".join(f"<li>{inline(re.sub(r'^\s*[-*•] ', '', l))}</li>" for l in lines)
            blocks.append(f"<ul>{items}</ul>")
        elif bullets:  # overskrift + liste i samme blokk
            head = [l for l in lines if l not in bullets]
            items = "".join(f"<li>{inline(re.sub(r'^\s*[-*•] ', '', l))}</li>" for l in bullets)
            blocks.append(f"<p>{'<br>'.join(inline(l) for l in head)}</p><ul>{items}</ul>")
        else:
            blocks.append(f"<p>{'<br>'.join(inline(l) for l in lines)}</p>")
    return ('<div style="font-family:-apple-system,Segoe UI,sans-serif;font-size:15px;'
            'line-height:1.5;color:#1c1c1a;max-width:560px">' + "".join(blocks) + "</div>")
