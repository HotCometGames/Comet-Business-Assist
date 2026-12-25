import os
import smtplib
import ssl
from email.message import EmailMessage

def flush_one(store):
    if os.getenv("COMET_EMAIL_ENABLED","false").lower()!="true":
        return
    required=["COMET_SMTP_HOST","COMET_SMTP_USER","COMET_SMTP_PASSWORD","COMET_EMAIL_FROM","COMET_EMAIL_TO"]
    if not all(os.getenv(x) for x in required):
        return
    item=store.claim_email()
    if not item: return
    try:
        msg=EmailMessage()
        msg["From"]=os.environ["COMET_EMAIL_FROM"]
        msg["To"]=os.environ["COMET_EMAIL_TO"]
        msg["Subject"]=item["subject"].replace("\r"," ").replace("\n"," ")[:200]
        msg.set_content(item["body"])
        with smtplib.SMTP(os.environ["COMET_SMTP_HOST"],int(os.getenv("COMET_SMTP_PORT","587")),timeout=20) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(os.environ["COMET_SMTP_USER"],os.environ["COMET_SMTP_PASSWORD"])
            smtp.send_message(msg)
        store.finish_email(item["id"],"sent")
    except Exception as exc:
        # Never log SMTP responses that could contain credentials/private details.
        store.finish_email(item["id"],"uncertain",type(exc).__name__+"; check email delivery before retrying")
