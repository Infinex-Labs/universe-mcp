import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
import httpx
import jwt
from stage_app import InsufficientScope, PrivateStage, StageSettings, bearer_identity, SCOPE
from request_scope import scoped_dir, verified_partition


class StageTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=generate_private_key(public_exponent=65537,key_size=2048)
        pem=cls.key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
        cls.cfg={"issuer":"https://identity.example.com","resource":"https://universe.example.com/mcp",
                 "public_keys":{"fixture":pem.decode()},"allowed_subjects":["a","b"],"requests_per_minute":10}
        cls.config=StageSettings.from_dict(cls.cfg)

    def token(self, sub, **updates):
        iat=int(time.time())
        claims={"sub":sub,"iat":iat,"exp":iat+100,"iss":self.config.issuer,"aud":self.config.resource,"scope":SCOPE}
        claims.update(updates)
        return "Bearer "+jwt.encode(claims,self.key,algorithm="RS256",headers={"typ":"at+jwt","kid":"fixture"})

    def test_pinned_audience_issuer_and_subject(self):
        a=bearer_identity(self.token("a").encode(),self.config)
        self.assertRegex(a,r"^[a-f0-9]{64}$")
        self.assertNotEqual(a,bearer_identity(self.token("b").encode(),self.config))
        for sub,changes in (("unknown",{}),("a",{"iss":"https://other.example.com"}),
                            ("a",{"aud":"https://other.example.com/mcp"}),
                            ("a",{"exp":int(time.time())+3600})):
            self.assertIsNone(bearer_identity(self.token(sub,**changes).encode(),self.config))
        with self.assertRaises(InsufficientScope):
            bearer_identity(self.token("a",scope="other").encode(),self.config)

    def test_config_and_partition_default(self):
        with self.assertRaises(ValueError):
            StageSettings.from_dict({**self.cfg,"resource":"http://universe.example.com/mcp"})
        with self.assertRaises(ValueError):
            StageSettings.from_dict({**self.cfg,"allowed_subjects":[]})
        with TemporaryDirectory() as d:
            root=Path(d)
            self.assertEqual(scoped_dir(root),root)
            with verified_partition("a"*64):
                self.assertEqual(scoped_dir(root).parent,root/"staging-tenants")
            self.assertEqual(scoped_dir(root),root)

    async def test_quota_scope_and_response_not_cached(self):
        from starlette.responses import JSONResponse
        seen=[]
        async def fake(scope, receive, send):
            seen.append([k for k,v in scope["headers"]])
            await JSONResponse({"ok":True},headers={"Cache-Control":"public"})(scope,receive,send)
        app=PrivateStage(fake,self.config)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            alice={"Authorization":self.token("a")}
            bob={"Authorization":self.token("b")}
            for _ in range(10):
                response=await client.get(self.config.resource,headers=alice)
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.headers["cache-control"],"no-store")
            self.assertEqual((await client.get(self.config.resource,headers=alice)).status_code,429)
            self.assertEqual((await client.get(self.config.resource,headers=bob)).status_code,200)
            self.assertTrue(all(b"authorization" not in header_keys for header_keys in seen))
