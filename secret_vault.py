#!/usr/bin/env python3
"""비밀번호로 짧은 비밀이나 작은 파일을 암호화합니다.

사용 예:
  python secret_vault.py encrypt-text --text "my-secret"
  python secret_vault.py decrypt-text "VAULT1:..."
  python secret_vault.py encrypt-file secrets.txt
  python secret_vault.py decrypt-file secrets.txt.enc

비밀번호는 VAULT_PASSWORD 환경 변수 또는 숨김 입력으로만 받습니다.
PBKDF2로 키를 분리하고 HMAC 카운터 스트림으로 암호화합니다.
암호문은 별도 HMAC으로 인증하며, 복호화 전에 반드시 검증합니다.
"""

import argparse
import base64
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys


PREFIX = "VAULT1:"
ITERATIONS = 600_000
FIELDS = {"v", "salt", "nonce", "ct", "tag"}


def get_password():
    password = os.environ.get("VAULT_PASSWORD")
    if password is None:
        password = getpass.getpass("Vault password: ")
    return password.encode("utf-8")


def derive_keys(password, salt):
    material = hashlib.pbkdf2_hmac(
        "sha256", password, salt, ITERATIONS, dklen=64
    )
    return material[:32], material[32:]


def xor_stream(data, key, nonce):
    # 각 블록은 nonce || 8바이트 빅엔디언 카운터의 HMAC입니다.
    output = bytearray(len(data))
    for offset in range(0, len(data), 32):
        counter = (offset // 32).to_bytes(8, "big")
        block = hmac.new(key, nonce + counter, hashlib.sha256).digest()
        chunk = data[offset:offset + 32]
        output[offset:offset + len(chunk)] = bytes(
            value ^ mask for value, mask in zip(chunk, block)
        )
    return bytes(output)


def b64encode(data):
    return base64.b64encode(data).decode("ascii")


def b64decode(value):
    if not isinstance(value, str):
        raise ValueError("Invalid token: base64 fields must be strings.")
    try:
        return base64.b64decode(value.encode("ascii"), validate=True)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Invalid token: malformed base64.") from exc


def encrypt(plaintext, password):
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = derive_keys(password, salt)
    ciphertext = xor_stream(plaintext, enc_key, nonce)
    tag = hmac.new(
        mac_key, salt + nonce + ciphertext, hashlib.sha256
    ).digest()
    blob = {
        "v": 1,
        "salt": b64encode(salt),
        "nonce": b64encode(nonce),
        "ct": b64encode(ciphertext),
        "tag": b64encode(tag),
    }
    encoded = json.dumps(blob, separators=(",", ":")).encode("ascii")
    return PREFIX + b64encode(encoded)


def decrypt(token, password):
    token = token.strip()
    if not token.startswith(PREFIX):
        raise ValueError("Invalid token: expected VAULT1: prefix.")
    try:
        blob = json.loads(b64decode(token[len(PREFIX):]).decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("Invalid token: malformed encoded JSON.") from exc
    if not isinstance(blob, dict) or set(blob) != FIELDS:
        raise ValueError("Invalid token: unexpected fields.")
    if type(blob["v"]) is not int or blob["v"] != 1:
        raise ValueError("Unsupported token version.")

    salt = b64decode(blob["salt"])
    nonce = b64decode(blob["nonce"])
    ciphertext = b64decode(blob["ct"])
    tag = b64decode(blob["tag"])
    if len(salt) != 16 or len(nonce) != 16 or len(tag) != 32:
        raise ValueError("Invalid token: incorrect field lengths.")

    enc_key, mac_key = derive_keys(password, salt)
    expected = hmac.new(
        mac_key, salt + nonce + ciphertext, hashlib.sha256
    ).digest()
    # 인증에 실패하면 평문을 생성하거나 출력하지 않습니다.
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Authentication failed: wrong password or damaged token.")
    return xor_stream(ciphertext, enc_key, nonce)


def write_new_file(path, data):
    # 배타적 생성으로 기존 파일을 덮어쓰지 않습니다.
    with open(path, "xb") as stream:
        try:
            stream.write(data)
        except BaseException:
            stream.close()
            try:
                os.unlink(path)
            except OSError:
                pass
            raise


def make_parser():
    parser = argparse.ArgumentParser(
        description="Encrypt short secrets and small files with a password."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    encrypt_text = commands.add_parser("encrypt-text")
    encrypt_text.add_argument("--text", help="Plaintext; defaults to stdin.")
    decrypt_text = commands.add_parser("decrypt-text")
    decrypt_text.add_argument(
        "token", nargs="?", help="VAULT1: token; defaults to stdin."
    )
    encrypt_file = commands.add_parser("encrypt-file")
    encrypt_file.add_argument("path")
    decrypt_file = commands.add_parser("decrypt-file")
    decrypt_file.add_argument("path")
    return parser


def main():
    args = make_parser().parse_args()
    try:
        if args.command == "encrypt-text":
            plaintext = (
                args.text.encode("utf-8")
                if args.text is not None else sys.stdin.buffer.read()
            )
            print(encrypt(plaintext, get_password()))
        elif args.command == "decrypt-text":
            token = (
                args.token if args.token is not None
                else sys.stdin.buffer.read().decode("ascii")
            )
            plaintext = decrypt(token, get_password())
            sys.stdout.buffer.write(plaintext)
            sys.stdout.buffer.flush()
        elif args.command == "encrypt-file":
            with open(args.path, "rb") as stream:
                plaintext = stream.read()
            token = encrypt(plaintext, get_password())
            write_new_file(args.path + ".enc", (token + "\n").encode("ascii"))
        else:
            if not args.path.endswith(".enc") or not args.path[:-4]:
                raise ValueError("Encrypted file path must end with .enc.")
            destination = args.path[:-4]
            if os.path.lexists(destination):
                raise FileExistsError(
                    "Refusing to overwrite existing file: " + destination
                )
            with open(args.path, "rb") as stream:
                token = stream.read().decode("ascii")
            plaintext = decrypt(token, get_password())
            write_new_file(destination, plaintext)
        return 0
    except (OSError, ValueError, EOFError, OverflowError) as exc:
        print("Error: " + str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nError: cancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
