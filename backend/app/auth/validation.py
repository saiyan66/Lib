from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute


class AuthRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as error:
                # Invalid input can contain the entire submitted credentials object.
                issues = [
                    {key: issue[key] for key in ("loc", "msg", "type")}
                    for issue in error.errors()
                ]
                raise RequestValidationError(issues) from None

        return handle
