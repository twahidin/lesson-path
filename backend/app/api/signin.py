"""Public sign-in: a class code, then a name and PIN. No bearer; these routes carry `student_id`."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.services import classes, students

router = APIRouter(prefix="/api/signin", tags=["signin"])

NO_CLASS = "No class has that code"
NOT_IN_CLASS = "That name isn't in this class"
WRONG_PIN = "That PIN isn't right"
LOCKED = "Too many tries. Ask your teacher to unlock you, or wait 5 minutes."


class CodeIn(BaseModel):
    code: str


class SignInIn(BaseModel):
    code: str
    student_id: int
    pin: str


@router.post("/class")
def lookup(body: CodeIn) -> dict:
    cls = classes.by_code(body.code)
    if cls is None:
        raise HTTPException(status_code=404, detail=NO_CLASS)
    roster = sorted(students.list_for(cls["id"]), key=lambda s: (s["name"].lower(), s["id"]))
    return {
        "class_name": cls["name"],
        "students": [{"id": s["id"], "name": s["name"]} for s in roster],
    }


@router.post("", response_model=None)
def sign_in(body: SignInIn) -> JSONResponse | dict:
    result = students.sign_in(body.code, body.student_id, body.pin)
    match result:
        case students.NotFound(what="class"):
            raise HTTPException(status_code=404, detail=NO_CLASS)
        case students.NotFound():
            raise HTTPException(status_code=404, detail=NOT_IN_CLASS)
        case students.Locked(until=until):
            return JSONResponse(status_code=423, content={"detail": LOCKED, "until": until})
        case students.BadPin(tries_left=left):
            return JSONResponse(status_code=401, content={"detail": WRONG_PIN, "tries_left": left})
        case students.SignedIn():
            return {
                "token": result.token,
                "student": {"id": result.student_id, "name": result.name},
                "class_name": result.class_name,
            }
