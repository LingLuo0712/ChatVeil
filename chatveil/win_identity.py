"""Windows-only key wrapping and per-grant local user verification."""

import hashlib
import secrets
from pathlib import Path

from .vault import pack, require

RP = "chatveil.localhost"
ORIGIN = "https://" + RP
ENTROPY = b"ChatVeil/Windows/synthetic/v1"


def protected_key(path: Path, *, create: bool) -> bytes:
    import win32crypt

    if create:
        protected = win32crypt.CryptProtectData(
            secrets.token_bytes(32), "ChatVeil synthetic", ENTROPY, None, None, 1
        )
        with path.open("xb") as stream:
            stream.write(protected)
        check_private(path, initialize=True)
    require(path.is_file() and not path.is_symlink())
    _, result = win32crypt.CryptUnprotectData(path.read_bytes(), ENTROPY, None, None, 1)
    require(len(result) == 32)
    return result


def check_private(path, *, initialize=False):
    """Reject remote volumes, reparse points and access for unrelated accounts."""
    import win32api
    import win32con
    import win32file
    import win32security as security

    require(path.is_absolute() and win32file.GetDriveType(path.anchor) == 3)
    require(all(not win32file.GetFileAttributes(str(p)) & 0x400 for p in [path, *path.parents]))
    token = security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    owner = security.GetTokenInformation(token, security.TokenUser)[0]
    system = security.ConvertStringSidToSid("S-1-5-18")
    flags = security.DACL_SECURITY_INFORMATION
    if initialize:
        acl = security.ACL()
        for sid in (owner, system):
            acl.AddAccessAllowedAceEx(
                security.ACL_REVISION, 3 if path.is_dir() else 0, 0x1F01FF, sid
            )
        security.SetNamedSecurityInfo(
            str(path),
            security.SE_FILE_OBJECT,
            flags
            | security.PROTECTED_DACL_SECURITY_INFORMATION
            | security.OWNER_SECURITY_INFORMATION,
            owner,
            None,
            acl,
            None,
        )
    descriptor = security.GetNamedSecurityInfo(
        str(path), security.SE_FILE_OBJECT, flags | security.OWNER_SECURITY_INFORMATION
    )
    require(descriptor.GetSecurityDescriptorOwner() == owner)
    acl = descriptor.GetSecurityDescriptorDacl()
    require(acl is not None and acl.GetAceCount() > 0)
    for i in range(acl.GetAceCount()):
        header, _, sid = acl.GetAce(i)
        require(header[0] == security.ACCESS_ALLOWED_ACE_TYPE and sid in (owner, system))


def server():
    from fido2.server import Fido2Server, reject_cross_origin
    from fido2.webauthn import PublicKeyCredentialRpEntity

    result = Fido2Server(
        PublicKeyCredentialRpEntity(id=RP, name="ChatVeil local demo"),
        verify_origin=lambda value: value == ORIGIN,
        verify_top_origin=reject_cross_origin,
    )
    result.timeout = 60000
    return result


def client(hwnd):
    from fido2.client import DefaultClientDataCollector
    from fido2.client.windows import WindowsClient

    require(hwnd and WindowsClient.is_available())
    return WindowsClient(DefaultClientDataCollector(ORIGIN), handle=hwnd)


def enroll(hwnd, path):
    """Only a direct local UI action may call this. Never replace an existing key."""
    from fido2.webauthn import (
        AuthenticatorAttachment,
        PublicKeyCredentialUserEntity,
        UserVerificationRequirement,
    )

    require(not path.exists())
    rp = server()
    options, state = rp.register_begin(
        PublicKeyCredentialUserEntity(
            id=secrets.token_bytes(32), name="ChatVeil", display_name="ChatVeil local demo"
        ),
        user_verification=UserVerificationRequirement.REQUIRED,
        authenticator_attachment=AuthenticatorAttachment.PLATFORM,
    )
    data = rp.register_complete(state, client(hwnd).make_credential(options.public_key))
    require(data.credential_data is not None)
    with path.open("xb") as stream:
        stream.write(bytes(data.credential_data))
    check_private(path, initialize=True)


def verify(hwnd, path, library, request_id, selected):
    from fido2.webauthn import AttestedCredentialData, UserVerificationRequirement

    if not path.is_file() or not selected:
        return False
    credential = AttestedCredentialData(path.read_bytes())
    challenge = hashlib.sha256(
        secrets.token_bytes(32) + pack(library, request_id, sorted(selected))
    ).digest()
    rp = server()
    options, state = rp.authenticate_begin(
        [credential], challenge=challenge, user_verification=UserVerificationRequirement.REQUIRED
    )
    result = client(hwnd).get_assertion(options.public_key).get_response(0)
    verified = rp.authenticate_complete(state, [credential], result)
    return secrets.compare_digest(credential.credential_id, verified.credential_id)
