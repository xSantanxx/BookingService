from fastapi.testclient import TestClient
from mainSys import app
import jwt
import os
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import psycopg

client = TestClient(app)

SECRET_TOKEN = os.getenv('security_token')
ALGORITM = "HS256"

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

def test_root():
    response = client.get("/")
    assert response.status_code == 201
    assert response.json() == {"message" : "Hello World"}

def test_regist():
    payload = {"student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"}
    response = client.post("/registration", json=payload)
    assert response.status_code == 201
    assert response.json() == {"student_name" : f"{payload['student_name']}", "message" : "Student is registered"}

def test_regist_dupli():
    payload = {"student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"}
    response = client.post("/registration", json=payload)
    assert response.status_code == 400
    assert response.json() == {"detail" : "This student has already been registered into the system"}

def test_regist_sec():
    payload = {"student_name": "b", "student_email": "b@gmail.com", "password_hash" : "123xyz"}
    response = client.post("/registration", json=payload)
    assert response.status_code == 201
    assert response.json() == {"student_name" : f"{payload['student_name']}", "message" : "Student is registered"}


def test_login():
    payload = {"student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"}
    response = client.post("/login", json=payload)
    assert response.status_code == 200

    data = response.json()

    assert data['token_type'] == "bearer"
    assert data['detail'] == "This student is logged in"

    token = data['token']
    assert isinstance(token, str)
    assert len(token) > 0

    decode_token = verify_token(token)
    assert decode_token is not None

    with psycopg.connect(f'host={os.getenv('db_host')} port={os.getenv('db_port')} dbname={os.getenv('db_name')} user={os.getenv('db_user')} password={os.getenv('db_pass')}') as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT student_id FROM students WHERE student_email = %s AND student_name = %s;", (payload["student_email"], payload["student_name"]))
                    stuId = cur.fetchone()
                    assert stuId
                    assert decode_token['sub'] == str(stuId[0])

def test_login_incorrectpass():
    payload = {"student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xy"}
    response = client.post("/login", json=payload)
    assert response.status_code == 401
    assert response.json() == {"detail" : "Incorrect email or password given"}

def test_login_incorrectemail():
    payload = {"student_name": "n", "student_email": "n1@gmail.com", "password_hash" : "123xyz"}
    response = client.post("/login", json=payload)
    assert response.status_code == 401
    assert response.json() == {"detail" : "Incorrect email or password given"}

def test_create_book():

    login_payload = {
        "student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {"room_name": "room 1", "capacity": 3, "start_time" : "10:00", "end_time": "10:30"}
    response = client.post("/createBooking", json=payload, headers=headers)
    assert response.status_code == 201
    assert response.json() == {"message": "Booking was successfully added"}

def test_two_book():

    login_payload = {
            "student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"
        }

    second_payload ={
        "student_name": "b", "student_email": "b@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    second_login_response = client.post("/login", json=second_payload)
    assert second_login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    sec_token = second_login_response.json()["token"]
    sec_headers = {"Authorization": f"Bearer {sec_token}"}

    payload = {"room_name": "room 1", "capacity": 3, "start_time" : "10:00", "end_time": "10:30"}
    sec_payload = {"room_name": "room 1", "capacity": 3, "start_time" : "10:00", "end_time": "10:30"}

    with ThreadPoolExecutor(max_workers=2) as executor:
        future1 = executor.submit(
            client.post,
            "/createBooking",
            json=payload,
            headers=headers
        )

        future2 = executor.submit(
            client.post,
            "/createBooking",
            json=sec_payload,
            headers=sec_headers
        )

        response = future1.result()
        sec_response = future2.result()

    responses = [response, sec_response]

    status_codes = sorted(res.status_code for res in responses)

    assert status_codes == [201, 409]

    success_response = next(res for res in responses
                            if res.status_code == 201)

    failure_response = next(res for res in responses
                            if res.status_code == 409)

    assert success_response.json() == {
        "message" : "Booking was successfully added"
    }

    assert failure_response.json() == {
        "detail" : "This time slot isn't available"
    }

def test_jwt_auth():
    login_payload = {"student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"}
    login_response = client.post("/login", json=login_payload)

    assert login_response.status_code == 200

    token = login_response.json()["token"]

    headers = {"Authorization" : f"Bearer {token}"}

    payload = {"room_name": "room 2", "capacity": 2, "start_time" : "10:00", "end_time": "10:30"}
    response = client.post("/createBooking", json=payload, headers=headers)

    assert response.status_code == 201

    response = client.post("/createBooking", json=payload)

    assert response.status_code == 401

    response = client.post("/createBooking", json=payload, headers={
        "Authorization" : "Bearer invalid_token"
    })

    assert response.status_code == 401

    modified_token = token + "error"

    response = client.post("/createBooking", json=payload, headers={
        "Authorization" : f"Bearer {modified_token}"
    })

    assert response.status_code == 401

def test_jwt_cancel():
    login_payload = {"student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"}
    login_response = client.post("/login", json=login_payload)

    assert login_response.status_code == 200

    sec_login_payload = {"student_name": "b", "student_email": "b@gmail.com", "password_hash" : "123xyz"}
    sec_login_response = client.post("/login", json=sec_login_payload)

    assert sec_login_response.status_code == 200

    token = sec_login_response.json()["token"]
    headers = {"Authorization" : f"Bearer {token}"}

    payload = {"room_name": "room 2", "capacity": 2, "start_time" : "10:00", "end_time": "10:30"}
    response = client.post("/cancelBooking", json=payload, headers=headers)

    assert response.status_code == 404
    assert response.json() == {"detail" : "Invalid booking"}

def test_avail_book():
    login_payload = {"student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"}
    login_response = client.post("/login", json=login_payload)
    
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization" : f"Bearer {token}"}

    payload = {"room_name": "room 2", "capacity": 2, "start_time" : "10:00", "end_time": "10:30"}
    response = client.request("GET","/getBook", json=payload, headers=headers)

    assert response.status_code == 200
    assert len(response.json()["bookings"]) > 0

    payload = {"room_name": "room 4", "capacity": 2, "start_time" : "10:00", "end_time": "10:30"}
    response = client.request("GET","/getBook", json=payload, headers=headers)

    assert response.status_code == 404
    assert response.json() == {"detail" : "There are no bookings"}


def test_create_book_different_user():

    login_payload = {
        "student_name": "b", "student_email": "b@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {"room_name": "room 1", "capacity": 3, "start_time" : "7:00", "end_time": "7:30"}
    response = client.post("/createBooking", json=payload, headers=headers)
    print(response.json())
    assert response.status_code == 201
    assert response.json() == {"message": "Booking was successfully added"}

def test_delete_book_different_user():

    login_payload = {
        "student_name": "b", "student_email": "b@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {"room_name": "room 1", "capacity": 3, "start_time" : "7:00", "end_time": "7:30"}
    response = client.post("/cancelBooking", json=payload, headers=headers)
    print(response.json())
    assert response.status_code == 200
    assert response.json() == {"message": "Booking was successfully removed"}


def test_delete_book_different_user_invalid():

    login_payload = {
        "student_name": "b", "student_email": "b@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {"room_name": "room 5", "capacity": 3, "start_time" : "7:00", "end_time": "7:30"}
    response = client.post("/cancelBooking", json=payload, headers=headers)
    print(response.json())
    assert response.status_code == 404
    assert response.json() == {"detail": "Room doesn't exist"}

def test_create_book_different_user_room():

    login_payload = {
        "student_name": "b", "student_email": "b@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {"room_name": "room 2", "capacity": 4, "start_time" : "7:00", "end_time": "7:30"}
    response = client.post("/createBooking", json=payload, headers=headers)
    print(response.json())
    assert response.status_code == 201
    assert response.json() == {"message": "Booking was successfully added"}


def test_create_book_invalid_time():

    login_payload = {
        "student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {"room_name": "room 1", "capacity": 3, "start_time" : "12:00", "end_time": "10:30"}
    response = client.post("/createBooking", json=payload, headers=headers)
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid time slot"}

def test_create_book_invalid_time_2():

    login_payload = {
        "student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {"room_name": "room 1", "capacity": 3, "start_time" : "12:00", "end_time": "12:00"}
    response = client.post("/createBooking", json=payload, headers=headers)
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid time slot"}


def test_create_book_overbook():

    login_payload = {
        "student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {"room_name": "room 1", "capacity": 3, "start_time" : "10:00", "end_time": "10:30"}
    response = client.post("/createBooking", json=payload, headers=headers)
    assert response.status_code == 409
    assert response.json() == {"detail": "This time slot isn't available"}

def test_create_book_overbook_2():

    login_payload = {
        "student_name": "n", "student_email": "n@gmail.com", "password_hash" : "123xyz"
    }

    login_response = client.post("/login", json=login_payload)
    assert login_response.status_code == 200

    token = login_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {"room_name": "room 1", "capacity": 3, "start_time" : "9:00", "end_time": "11:00"}
    response = client.post("/createBooking", json=payload, headers=headers)
    assert response.status_code == 409
    assert response.json() == {"detail": "This time slot isn't available"}