"""Single-owner, short-lived signed sessions for the remote dashboard."""
import hashlib
import hmac
import secrets
import threading
import time

COOKIE="__Host-comet_session"
SESSION_AGE=8*60*60

class Auth:
    def __init__(self, key):
        self.key=key.encode()
        self.lock=threading.Lock()
        self.failures=[]
    def _sign(self, payload):
        return hmac.new(self.key,b"comet-session-v1:"+payload.encode(),hashlib.sha256).hexdigest()
    def issue(self):
        payload=f"{int(time.time())+SESSION_AGE}.{secrets.token_urlsafe(24)}"
        return payload+"."+self._sign(payload)
    def verify(self, token):
        if not token or len(token)>200: return False
        try:
            expires,nonce,signature=token.split(".")
            expiration=int(expires)
            if not nonce or expiration<=time.time() or expiration>time.time()+SESSION_AGE+1: return False
            return hmac.compare_digest(signature,self._sign(expires+"."+nonce))
        except (ValueError,TypeError,UnicodeError):
            return False
    def login(self, supplied):
        with self.lock:
            ts=time.monotonic()
            self.failures=[x for x in self.failures if ts-x<60]
            if len(self.failures)>=8: return False,429
            valid=hmac.compare_digest(supplied.encode(),self.key)
            if valid:
                self.failures.clear()
                return True,200
            self.failures.append(ts)
            return False,401
