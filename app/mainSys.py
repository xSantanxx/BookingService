from fastapi import FastAPI, HTTPException, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr
from passlib.context import CryptContext
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
import jwt
import psycopg
import os
from dotenv import load_dotenv

load_dotenv()

SECRET_TOKEN = os.getenv('security_token')
ALGORITM = "HS256"
ny_timezone = ZoneInfo("America/New_York")

bearer = HTTPBearer()

pass_hash = CryptContext(schemes=["bcrypt"], deprecated="auto")

class StudentInfo(BaseModel):
    student_name: str
    student_email: EmailStr
    password_hash: str

class RoomInfo(BaseModel):
    room_name: str
    capacity: int
    start_time: str
    end_time: str

def hash_pass(password_hash: str) -> str:
    return pass_hash.hash(password_hash)

def verf_pass(password_hash: str, hash_password: str) -> bool:
    return pass_hash.verify(password_hash, hash_password)

def create_access_token(student_id: str, expires_min: int = 30) -> str:
    payload = {
        "sub": student_id,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=expires_min),
    }
    return jwt.encode(payload, SECRET_TOKEN, algorithm=ALGORITM)

def verify_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, SECRET_TOKEN, algorithms=[ALGORITM])
        return payload
    except jwt.ExpiredSignatureError:
        print("Your login session has been expired")
        return None
    except jwt.InvalidTokenError:
        print("Invalid token")
        return None

def current_student(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    payload = verify_token(credentials.credentials)

    if payload is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    else:
        return int(payload["sub"])


app = FastAPI()

@app.get("/", status_code=status.HTTP_201_CREATED)
async def root():
    return {"message" : "Hello World"}


@app.post("/registration", status_code=status.HTTP_201_CREATED)
async def regist(student: StudentInfo):
    crypt_pass = hash_pass(student.password_hash)

    try:
        with psycopg.connect(f'host={os.getenv('db_host')} port={os.getenv('db_port')} dbname={os.getenv('db_name')} user={os.getenv('db_user')} password={os.getenv('db_pass')}') as conn:
            with conn.cursor() as cur:

                cur.execute("SELECT student_id FROM students WHERE student_email = %s OR student_name = %s;", (student.student_email, student.student_name))

                if cur.fetchone():
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This student has already been registered into the system")

                cur.execute("INSERT INTO students (student_name, student_email, password_hash) VALUES (%s, %s, %s) RETURNING student_id, student_name, student_email", (student.student_name, student.student_email, crypt_pass))

                conn.commit()

            return {"student_name" : student.student_name, "message" : "Student is registered"}

    except psycopg.Error as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Database error: {e}")

@app.post("/login", status_code=status.HTTP_200_OK)
async def login(student: StudentInfo):

    try:
        with psycopg.connect(f'host={os.getenv('db_host')} port={os.getenv('db_port')} dbname={os.getenv('db_name')} user={os.getenv('db_user')} password={os.getenv('db_pass')}') as conn:
            with conn.cursor() as cur:

                cur.execute("SELECT student_id, password_hash FROM students WHERE student_email = %s;", (student.student_email,))

                stuInfo = cur.fetchone()

                if stuInfo:
                    result = verf_pass(student.password_hash, stuInfo[1])
                    if result:
                        jwtToken = create_access_token(str(stuInfo[0]))
                        return {"token" : jwtToken, "token_type" : "bearer", "detail" : "This student is logged in"}
                    else:
                        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password given")
                else:
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password given")


    except psycopg.Error as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Database error: {e}")

@app.post("/createBooking", status_code=status.HTTP_201_CREATED)
async def createBook(room:RoomInfo, student_id: int = Depends(current_student)):

    try:
        with psycopg.connect(f'host={os.getenv('db_host')} port={os.getenv('db_port')} dbname={os.getenv('db_name')} user={os.getenv('db_user')} password={os.getenv('db_pass')}') as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT room_id, room_capacity FROM rooms WHERE room_name = %s FOR UPDATE; """, (room.room_name,))

                        room_info = cur.fetchone()

                        if room_info:

                            if room.capacity > room_info[1]:
                                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Your capacity is too large for this room")


                            cur.execute("SELECT start_time, end_time FROM bookings WHERE room_id = %s;", (room_info[0],))
                            ava = cur.fetchall()

                            if not ava:
                                parse_st_time = datetime.strptime(room.start_time, "%H:%M")
                                full_st_time = datetime.combine(date.today(), parse_st_time.time(), tzinfo=ny_timezone)

                                parse_end_time = datetime.strptime(room.end_time, "%H:%M")
                                full_end_time = datetime.combine(date.today(), parse_end_time.time(), tzinfo=ny_timezone)

                                if parse_end_time == parse_st_time:
                                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid time slot")

                                if parse_end_time <= parse_st_time:
                                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid time slot")

                                diff = parse_end_time - parse_st_time

                                max_time = timedelta(hours=2)
                                timeSlot = timedelta(minutes=30)

                                if diff < timeSlot:
                                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Booking must be at least 30 minutes long")

                                if diff > max_time:
                                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The time gap is too large")

                                cur.execute("INSERT INTO bookings (room_id, student_id, start_time, end_time) VALUES (%s, %s, %s, %s);", (room_info[0], student_id, full_st_time, full_end_time))

                                return {"message" : "Booking was successfully added"}
                            else:
                                parse_st_time = datetime.strptime(room.start_time, "%H:%M")
                                full_st_time = datetime.combine(date.today(), parse_st_time.time(), tzinfo=ny_timezone)
                                
                                parse_end_time = datetime.strptime(room.end_time, "%H:%M")
                                full_end_time = datetime.combine(date.today(), parse_end_time.time(), tzinfo=ny_timezone)

                                if parse_end_time <= parse_st_time:
                                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid time slot")

                                if parse_end_time == parse_st_time:
                                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid time slot")

                                diff = parse_end_time - parse_st_time

                                max_time = timedelta(hours=2)
                                timeSlot = timedelta(minutes=30)

                                if diff < timeSlot:
                                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Booking must be at least 30 minutes long")

                                if diff > max_time:
                                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The time gap is too large")


                                for i in range(len(ava)):
                                    start_time = ava[i][0]
                                    end_time = ava[i][1]

                                    if full_st_time < end_time and full_end_time > start_time:
                                        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This time slot isn't available")

                                cur.execute("INSERT INTO bookings (room_id, student_id, start_time, end_time) VALUES (%s, %s, %s, %s);", (room_info[0], student_id, full_st_time, full_end_time))
                                
                                return {"message" : "Booking was successfully added"}

                        else:
                            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid room")


    except psycopg.Error as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Database error: {e}")

@app.post("/cancelBooking", status_code=status.HTTP_200_OK)
async def removeBook(room:RoomInfo, student_id: int = Depends(current_student)):
    try:
            with psycopg.connect(f'host={os.getenv('db_host')} port={os.getenv('db_port')} dbname={os.getenv('db_name')} user={os.getenv('db_user')} password={os.getenv('db_pass')}') as conn:
                        with conn.cursor() as cur:

                            cur.execute("SELECT room_id FROM rooms WHERE room_name = %s;", (room.room_name,))
                            room_id = cur.fetchone()

                            if room_id:
                                cur.execute("SELECT booking_id, start_time, end_time FROM bookings WHERE room_id = %s AND student_id = %s;", (room_id[0], student_id,))
                                ava = cur.fetchall()

                                if ava:
                                    parse_st_time = datetime.strptime(room.start_time, "%H:%M")
                                    full_st_time = datetime.combine(date.today(), parse_st_time.time(), tzinfo=ny_timezone)
                                                                    
                                    parse_end_time = datetime.strptime(room.end_time, "%H:%M")
                                    full_end_time = datetime.combine(date.today(), parse_end_time.time(), tzinfo=ny_timezone)

                                    for i in range(len(ava)):
                                        start_time = ava[i][1]
                                        end_time = ava[i][2]

                                        if full_st_time == start_time and full_end_time == end_time:
                                            cur.execute("DELETE FROM bookings WHERE start_time = %s AND end_time = %s AND booking_id = %s", (start_time, end_time, ava[i][0],))

                                    return {"message":"Booking was successfully removed"}
                                else:
                                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid booking")
                            else:
                                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room doesn't exist")
    except psycopg.Error as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Database error: {e}")


@app.get("/getBook", status_code=status.HTTP_200_OK)
async def getBook(room:RoomInfo, student_id: int = Depends(current_student)):
    try:
            with psycopg.connect(f'host={os.getenv('db_host')} port={os.getenv('db_port')} dbname={os.getenv('db_name')} user={os.getenv('db_user')} password={os.getenv('db_pass')}') as conn:
                        with conn.cursor() as cur:

                            cur.execute("SELECT room_id FROM rooms WHERE room_name = %s;", (room.room_name,))
                            room_id = cur.fetchone()

                            if room_id:
                                cur.execute("SELECT start_time, end_time FROM bookings WHERE room_id = %s", (room_id[0], ))
                                ava = cur.fetchall()

                                if ava:
                                    package = []
                                    for i in range(len(ava)):
                                        start_time = ava[i][0]
                                        end_time = ava[i][1]

                                        package.append({"Start" : start_time, "End" : end_time})

                                    return {"message: " : "Here are the used bookings", "bookings" : package}
                                else:
                                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="There are no bookings")
                            else:
                                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room doesn't exist")
    except psycopg.Error as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Database error: {e}")



