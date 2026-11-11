"""Ukesrapporten: oppsummering av forrige uke + plan for denne, sendt på e-post.

Rapporten lages ved å kjøre den samme agent-løkka som chatten, med en fast
bestilling som melding. Da kan AI-en slå opp data og lagre ukeplanen med de
samme verktøyene. Rapporten starter også en ny samtale i appen, så du kan
svare på den direkte ("flytt fingerbrett til onsdag").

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

REPORT_PROMPT = """Det er mandag morgen. Lag ukesbrevet mitt.
1. Oppsummer forrige uke ({prev_from} til {prev_to}): hva jeg gjorde mot planen \
(get_plan med week_start {prev_from}, og get_sessions), belastning, og progresjon eller høydepunkter.
2. Kort status mot målene mine.
3. Lag planen for denne uka (week_start {week_from}) dag for dag med set_plan, tilpasset forrige uke, \
belastningen, målene og det du vet om meg. Finnes det allerede en god plan, behold den.
4. Svar med selve brevet: korte avsnitt med overskrift i **fet** skrift, planen som punktliste per dag \
(«- Man: Max hangs …», hviledager med), maks ca. 300 ord, og avslutt med én ting jeg skal fokusere på."""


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
        week_from=key,
    )
    result = chat.run_agent(chat.start_conversation(), prompt, show_user=False)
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
