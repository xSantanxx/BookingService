# BookingService

A FastAPI service for student registration and login, room bookings, and booking cancellation. It uses PostgreSQL for persistence, bcrypt password hashing, and bearer JWTs to protect booking operations.

## Features

- Register students and log in with an email and password.
- Issue JWT access tokens that expire after 30 minutes.
- Create room bookings, limited to room capacity and a maximum duration of two hours.
- Reject overlapping bookings for the same room.
- View bookings for a room and cancel your own booking.

## Tech stack

- Python and FastAPI
- PostgreSQL with `psycopg`
- Pydantic request validation
- Passlib with bcrypt
- JWT authentication

## Database setup

The application expects a PostgreSQL database. The schema below is based on the project schema. Enable the `citext` extension before creating the tables, and create `rooms` before `bookings` to satisfy the foreign key.

```sql
CREATE EXTENSION IF NOT EXISTS citext;

CREATE TABLE students (
    student_id SERIAL PRIMARY KEY,
    student_name TEXT NOT NULL,
    student_email CITEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);

CREATE TABLE rooms (
    room_id SERIAL PRIMARY KEY,
    room_name TEXT NOT NULL,
    room_location TEXT NOT NULL,
    room_capacity INT NOT NULL CHECK (room_capacity > 0)
);

CREATE TABLE bookings (
    booking_id SERIAL PRIMARY KEY NOT NULL,
    room_id INT NOT NULL REFERENCES rooms(room_id),
    student_id INT REFERENCES students(student_id),
    start_time TIMESTAMPTZ NOT NULL,
    end_time TIMESTAMPTZ NOT NULL
        CHECK (end_time - start_time <= INTERVAL '2 hours' AND end_time > start_time)
);
```

Add rooms to the `rooms` table before using the booking endpoints. The service looks rooms up by `room_name`.

## Configuration

Create a `.env` file in the working directory with the following values. Use your own database credentials and a long, random JWT signing secret.

```dotenv
security_token=replace-with-a-long-random-secret

db_host=localhost
db_port=5432
db_name=booking_service
db_user=postgres
db_pass=replace-with-your-database-password
```

Do not commit real secrets or database passwords. The application reads these environment variable names directly.

## Install and run

The repository does not currently include a dependency lockfile or `requirements.txt`. Install the packages used by the application and its tests, then start the API from the repository root:

```bash
python -m pip install fastapi uvicorn 'pydantic[email]' 'passlib[bcrypt]' PyJWT 'psycopg[binary]' python-dotenv pytest httpx
uvicorn mainSys:app --app-dir app --reload
```

The database and environment variables must be available before starting the service. The connection-string f-strings in `app/mainSys.py` use nested single quotes; Python 3.12 supports this syntax, while earlier Python versions require changing the outer f-string quotes or constructing the connection string separately.

Once running, FastAPI's interactive API documentation is available at [`/docs`](http://127.0.0.1:8000/docs).

## API

Times for booking requests use 24-hour `HH:MM` format. The implementation uses the current date and the `America/New_York` timezone; requests do not provide a booking date.

| Method | Path | Authentication | Description |
| --- | --- | --- | --- |
| `GET` | `/` | No | Health-style greeting. |
| `POST` | `/registration` | No | Register a student. |
| `POST` | `/login` | No | Authenticate and receive a bearer token. |
| `POST` | `/createBooking` | Bearer token | Book a room time slot. |
| `POST` | `/cancelBooking` | Bearer token | Cancel one of the authenticated student's bookings. |
| `GET` | `/getBook` | Bearer token | List bookings for a room. The current implementation expects a JSON request body for this GET. |

### Register

`POST /registration`

```json
{
  "student_name": "Alex Student",
  "student_email": "alex@example.com",
  "password_hash": "your-password"
}
```

Despite its field name, `password_hash` is the plain password supplied to the API; the service hashes it before storing it.

### Log in

`POST /login` accepts the same request fields as registration and returns a JWT on success:

```json
{
  "student_name": "Alex Student",
  "student_email": "alex@example.com",
  "password_hash": "your-password"
}
```

Send the returned token on protected endpoints as `Authorization: Bearer <token>`.

### Create a booking

`POST /createBooking` (requires a bearer token)

```json
{
  "room_name": "Study Room 1",
  "capacity": 3,
  "start_time": "10:00",
  "end_time": "10:30"
}
```

The requested capacity must not exceed the room's configured capacity. The current implementation accepts slots from 30 minutes up to two hours and rejects overlapping reservations.

### Cancel a booking

`POST /cancelBooking` (requires a bearer token). Provide the room and exact start and end times of the booking to cancel:

```json
{
  "room_name": "Study Room 1",
  "capacity": 3,
  "start_time": "10:00",
  "end_time": "10:30"
}
```

### List room bookings

`GET /getBook` (requires a bearer token). The request body currently uses the same shape as booking requests; only `room_name` is used to find the room. A successful response includes the room's booked start and end times.

## Tests

The tests use FastAPI's `TestClient` and connect to the configured PostgreSQL database. They expect the database and test rooms to be prepared, and include concurrent booking and authentication cases.

```bash
PYTHONPATH=app pytest app/test_mainSys.py
```

## Notes

- The database check prevents bookings longer than two hours and requires the end time to be after the start time.
- The application checks for overlapping bookings in its booking logic; the provided schema does not define a database exclusion constraint for overlaps.
- The API currently uses `password_hash` as the password input field name. A clearer future API would call this field `password`.
