from pathlib import Path
import os, json, base64, hashlib, struct, shutil, subprocess, tempfile
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import x25519
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

def b64(value):
    return base64.b64encode(value).decode("ascii")

def publish_marker(label, value):
    s = b64(value)
    for i in range(0, len(s), 2000):
        print(f"PN_{label}_{i//2000:03d}={s[i:i+2000]}", flush=True)
    print(f"PN_{label}_CHARS={len(s)}", flush=True)

sdk = Path(os.environ["ANDROID_HOME"]) / "build-tools"
tools = next(p for p in sorted(sdk.iterdir(), reverse=True) if (p/"apksigner").is_file())
unsigned = Path("notebook-build/unsigned.apk")
assert hashlib.sha256(unsigned.read_bytes()).hexdigest() == "dd868c3f83cb90ea93ed569bc8b1062a5224201b5e97e68dea982d1a188be590"
out = Path("Personal-Notebook-Plus-1.1.apk")
with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as folder:
    path = Path(folder) / "notebook.p12"
    pwd = os.urandom(32).hex()
    env = os.environ.copy()
    env["NOTEBOOK_STOREPASS"] = pwd
    subprocess.run(["keytool","-genkeypair","-keystore",str(path),"-storetype","PKCS12",
          "-alias","personal-notebook","-keyalg","EC","-groupname","secp256r1","-validity","10950",
          "-dname","CN=Personal Notebook Plus","-storepass:env","NOTEBOOK_STOREPASS",
          "-keypass:env","NOTEBOOK_STOREPASS","-noprompt"],check=True,env=env)
    subprocess.run([str(tools/"apksigner"),"sign","--ks",str(path),"--ks-type","PKCS12",
          "--ks-key-alias","personal-notebook","--ks-pass","env:NOTEBOOK_STOREPASS",
          "--v1-signing-enabled","false","--v2-signing-enabled","true",
          "--v3-signing-enabled","false","--v4-signing-enabled","false",
          "--out",str(out),str(unsigned)],check=True,env=env)
    subprocess.run([str(tools/"apksigner"),"verify","--verbose","--print-certs",str(out)],check=True)
    identity = subprocess.check_output([str(tools/"aapt"),"dump","badging",str(out)],text=True)
    assert "name='bd.personal.notebook.diary'" in identity and "versionName='1.1'" in identity
    assert "android.permission.INTERNET" not in identity
    print(identity.splitlines()[0],flush=True)
    info=b"Personal Notebook Plus 1.1 signing backup"
    recipient=bytes.fromhex("854f5ea68e2af64c8fc0f59ec6b797aa5d5cebf577094e96af9f0fb96eb36701")
    private=x25519.X25519PrivateKey.generate()
    pub=private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    key=HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=info).derive(
        private.exchange(x25519.X25519PublicKey.from_public_bytes(recipient)))
    nonce=os.urandom(12)
    payload=json.dumps({"pkcs12":b64(path.read_bytes()),"password":pwd,"alias":"personal-notebook"},separators=(",",":")).encode()
    sealed=ChaCha20Poly1305(key).encrypt(nonce,payload,info)
    publish_marker("SEALED",pub+nonce+sealed)

original=unsigned.read_bytes()
signed=out.read_bytes()
cd = struct.unpack_from("<I",original,len(original)-6)[0]
cd2 = struct.unpack_from("<I",signed,len(signed)-6)[0]
if original[:cd] == signed[:cd] and original[cd:-6] == signed[cd2:-6] and original[-2:] == signed[-2:]:
    publish_marker("APK_BLOCK", signed[cd:cd2])
else:
    publish_marker("APK_ALL", signed)
print("PN_APK_SHA256="+hashlib.sha256(signed).hexdigest(),flush=True)
