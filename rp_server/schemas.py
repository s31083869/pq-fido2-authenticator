"""Pydantic schemas for request/response payloads."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field, StrictStr


class RegisterOptionsRequest(BaseModel):
    username: str
    display_name: str


class RegisterVerifyRequest(BaseModel):
    username: str
    credential: dict


class AuthenticateOptionsRequest(BaseModel):
    username: str


class AuthenticateVerifyRequest(BaseModel):
    username: str
    credential: dict


class CredentialStatusRequest(BaseModel):
    """POST /credentials/status 的請求內容（Day 11）。

    credentialIds：前端從 Authenticator 清單取得的 credential ID（base64url 字串）。
    StrictStr 不接受數字等非字串；最多 100 個，避免一次查詢大量 ID（day-11.md T1c）。
    """

    credentialIds: List[StrictStr] = Field(max_length=100)


class RPResponse(BaseModel):
    success: bool = True
    message: Optional[str] = None
    data: Optional[dict] = None


class RegisterOptionsResponse(BaseModel):
    challenge: str
    rp: dict
    user: dict
    pubKeyCredParams: List[dict]
    timeout: int
    attestation: Literal["none"] = "none"
    authenticatorSelection: dict
    extensions: dict = Field(default_factory=dict)
    excludeCredentials: List[dict] = Field(default_factory=list)


class AuthenticateOptionsResponse(BaseModel):
    challenge: str
    rpId: str
    allowCredentials: List[dict]
    timeout: int
    userVerification: Literal["preferred"] = "preferred"
