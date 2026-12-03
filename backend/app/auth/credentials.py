from typing import Annotated

from pwdlib import PasswordHash
from pydantic import AfterValidator, EmailStr

AccountEmail = Annotated[EmailStr, AfterValidator(str.lower)]
MIN_PASSWORD_LENGTH = 15
MAX_PASSWORD_LENGTH = 128

password_hasher = PasswordHash.recommended()
