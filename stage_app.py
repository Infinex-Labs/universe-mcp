"""Private staging entrypoint. Trust pinned public keys, not the request Host or user headers."""
from __future__ import annotations
from collections import defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import time
from typing import Mapping
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
import jwt
from starlette.responses import JSONResponse
from request_scope import verified_partition

SCOPE = "universe:read"
META_PATH = "/.well-known/oauth-protected-resource/mcp"
_ID = re.compile(r"[A-Za-z0-9._:|@/-]{1,180}", re.ASCII)
_KID = re.compile(r"[A-Za-z0-9._-]{1,80}", re.ASCII)
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}", re.ASCII)


def https_url(value, *, resource=False):
    p = urlsplit(value)
    if (p.scheme != "https" or p.query or p.fragment or p.username is not None or p.password is not None
            or p.port is not None or not p.hostname or not _HOST.fullmatch(p.hostname) or
            p.netloc != p.hostname or (p.path != "/mcp" if resource else "//" in p.path or "\\" in p.path)):
        raise ValueError("Set canonical HTTPS issuer and MCP resource URLs; endpoint must end in /mcp")
    if not resource and not re.fullmatch(r"(?:/[A-Za-z0-9._~-]+)*/?", p.path, re.ASCII):
        raise ValueError("Invalid issuer path")
    if any(segment in {".", ".."} for segment in p.path.split("/")):
        raise ValueError("URL path contains a dot segment")
    return p


@dataclass(frozen=True)
class StageSettings:
    issuer: str
    resource: str
    subject_allowlist: frozenset[str]
    public_keys: Mapping[str, RSAPublicKey]
    requests_per_minute: int = 45

    @staticmethod
    def from_dict(raw):
        issuer, resource = raw["issuer"], raw["resource"]
        https_url(issuer)
        https_url(resource, resource=True)
        subs = raw["allowed_subjects"]
        if not isinstance(subs, list) or not 1 <= len(subs) <= 100 or any(
            not isinstance(x,str) or not _ID.fullmatch(x) for x in subs
        ):
            raise ValueError("Staging needs a finite allowlist of identity-provider subjects")
        inputs = raw["public_keys"]
        if not isinstance(inputs,dict) or not 1 <= len(inputs) <= 8:
            raise ValueError("Supply between one and eight pinned public signing keys")
        keys = {}
        for kid,pem in inputs.items():
            if not _KID.fullmatch(kid) or not isinstance(pem,str) or len(pem)>8192:
                raise ValueError("Invalid public key configuration")
            key = serialization.load_pem_public_key(pem.encode("ascii"))
            if not isinstance(key, RSAPublicKey) or key.key_size < 2048:
                raise ValueError("Require an RSA public key of at least 2048 bits")
            keys[kid]=key
        quota = raw.get("requests_per_minute",45)
        if type(quota) is not int or not 10 <= quota <= 240:
            raise ValueError("Use a request budget between 10 and 240 per minute")
        return StageSettings(issuer,resource,frozenset(subs),keys,quota)


class InsufficientScope(Exception):
    """JWT was verified, but the operation's required scope was not granted."""


def bearer_identity(text: bytes, config: StageSettings) -> str | None:
    if not text[:7].lower()==b"bearer " or not 8 <= len(text) <= 8192:
        return None
    try:
        token = text[7:].decode("ascii")
        header = jwt.get_unverified_header(token)
        if (header.get("alg")!="RS256" or header.get("typ") not in ("at+jwt","application/at+jwt")
                or any(k in header for k in ("crit","jku","jwk","x5u"))):
            return None
        kid=header.get("kid")
        if not isinstance(kid,str) or kid not in config.public_keys:
            return None
        body=jwt.decode(token,key=config.public_keys[kid],algorithms=["RS256"],issuer=config.issuer,
                        audience=config.resource, leeway=10,
                        options={"require":["iss","sub","aud","iat","exp","scope"],"strict_aud":True})
        sub=body["sub"]
        if (not isinstance(sub,str) or sub not in config.subject_allowlist
                or type(body["exp"]) is not int or type(body["iat"]) is not int
                or not 0<body["exp"]-body["iat"]<=900 or body["exp"]<=time.time()):
            return None
        scope=body["scope"]
        if not isinstance(scope,str) or len(scope)>512 or ("nbf" in body and type(body["nbf"]) is not int):
            return None
        if SCOPE not in scope.split():
            raise InsufficientScope
        return sha256((config.issuer+"\0"+sub).encode()).hexdigest()
    except (jwt.PyJWTError,ValueError,TypeError,UnicodeError,OverflowError):
        return None


class PrivateStage:
    """MCP ASGI guard for controlled staging; no user enrollments or OAuth issuer embedded."""
    def __init__(self,app,config:StageSettings):
        self.app,self.config=app,config
        self.origin="https://"+urlsplit(config.resource).netloc
        self.hosts={urlsplit(config.resource).netloc.encode(),(urlsplit(config.resource).netloc+":443").encode()}
        self.challenge=f'Bearer resource_metadata="{self.origin}{META_PATH}", scope="{SCOPE}"'
        self.requests=defaultdict(deque)

    async def __call__(self,scope,receive,send):
        kind=scope["type"]
        if kind=="lifespan":
            await self.app(scope,receive,send)
            return
        if kind!="http":
            await send({"type":"websocket.close","code":1008})
            return
        hdr=scope.get("headers",[])
        values=lambda key: [v for k,v in hdr if k==key]
        host=values(b"host")
        origin=values(b"origin")
        uri=scope["path"]
        if len(host)!=1 or host[0].lower() not in self.hosts or (origin and origin!=[self.origin.encode()]):
            await JSONResponse({"error":"request_rejected"},status_code=421)(scope,receive,send)
            return
        if uri==META_PATH and scope["method"]=="GET":
            await JSONResponse({"resource":self.config.resource,"authorization_servers":[self.config.issuer],
                                "scopes_supported":[SCOPE],"bearer_methods_supported":["header"]},
                               headers={"Cache-Control":"public, max-age=300"})(scope,receive,send)
            return
        if uri!="/mcp":
            await JSONResponse({"error":"not_found"},status_code=404)(scope,receive,send)
            return
        auth=values(b"authorization")
        try:
            identity=bearer_identity(auth[0],self.config) if len(auth)==1 else None
        except InsufficientScope:
            await JSONResponse({"error":"insufficient_scope"},status_code=403,
                               headers={"WWW-Authenticate":self.challenge+', error="insufficient_scope"',
                                        "Cache-Control":"no-store"})(scope,receive,send)
            return
        if identity is None:
            await JSONResponse({"error":"unauthorized"},status_code=401,
                               headers={"WWW-Authenticate":self.challenge,"Cache-Control":"no-store"})(scope,receive,send)
            return
        now=time.monotonic()
        history=self.requests[identity]
        while history and history[0]<=now-60:
            history.popleft()
        if len(history)>=self.config.requests_per_minute:
            await JSONResponse({"error":"rate_limited"},status_code=429,
                               headers={"Retry-After":"60","Cache-Control":"no-store"})(scope,receive,send)
            return
        history.append(now)
        # No raw bearer token in provider calls or app logging. Context survives async handlers.
        cleaned=dict(scope,headers=[(k,v) for k,v in hdr if k!=b"authorization"])
        async def no_store_send(message):
            if message["type"]=="http.response.start":
                headers=[(k,v) for k,v in message.get("headers",[]) if k.lower()!=b"cache-control"]
                message=dict(message,headers=headers+[(b"cache-control",b"no-store")])
            await send(message)
        with verified_partition(identity):
            await self.app(cleaned,receive,no_store_send)


def create_app(config: StageSettings):
    from mcp.server.transport_security import TransportSecuritySettings
    from server import mcp
    host=urlsplit(config.resource).netloc
    if mcp._session_manager is not None:
        raise RuntimeError("Staging must run in its own process, separate from the local MCP app")
    mcp.settings.transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,allowed_hosts=[host,host+":443"],allowed_origins=["https://"+host])
    return PrivateStage(mcp.streamable_http_app(),config)


def from_env():
    """Uvicorn factory. Read only the explicit staging config, containing public keys, not secrets."""
    path=Path(os.environ["UNIVERSE_STAGE_CONFIG"])
    with path.open("rb") as file:
        config=file.read(65537)
    if len(config)>65536:
        raise ValueError("Staging configuration is too large")
    return create_app(StageSettings.from_dict(json.loads(config)))
