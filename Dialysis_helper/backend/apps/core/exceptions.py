from rest_framework import status
from rest_framework.exceptions import APIException


class CodedError(APIException):
    """Error con un código estable que los clientes pueden interpretar.

    Respuesta: {"code": "<codigo>", "detail": "<mensaje para la persona usuaria>"}.
    """

    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, code: str, detail: str, status_code: int | None = None):
        if status_code is not None:
            self.status_code = status_code
        super().__init__(detail={"code": code, "detail": detail}, code=code)
