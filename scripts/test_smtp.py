"""Tester innlogging mot e-postserveren (iCloud) uten å sende noe.

Kjør:  .venv/bin/python scripts/test_smtp.py
Passordet skrives inn skjult og lagres ikke.
"""

import getpass
import smtplib
import ssl

HOST = "smtp.mail.me.com"

user = input("iCloud-adresse (f.eks. navn@icloud.com): ").strip()
password = getpass.getpass("App-spesifikt passord (vises ikke): ").strip()
print(f"Passordet er {len(password)} tegn langt (forventet 19, format xxxx-xxxx-xxxx-xxxx).")

try:
    with smtplib.SMTP(HOST, 587, timeout=30) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(user, password)
    print("✅ Innlogging OK! Bruk akkurat disse verdiene i `fly secrets set`.")
except smtplib.SMTPAuthenticationError as e:
    print(f"❌ Innlogging avvist: {e.smtp_code} {e.smtp_error.decode(errors='replace')}")
