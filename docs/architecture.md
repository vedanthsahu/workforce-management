# Architecture

SeatBook is one web app and one API with one database. The chatbot runs inside the API; it is not a separate service.

```mermaid
flowchart LR
    user([Browser]) --> web[Next.js frontend]
    user --> api[FastAPI backend<br/>includes the chatbot]
    api --> db[(PostgreSQL)]
    api --> files[(File storage<br/>floor plans)]
    api --> mail[E-mail service]
    api --> id[Microsoft sign-in<br/>and directory]
```

| Part | Technology |
|---|---|
| Frontend | Next.js 15, React 19, TypeScript, axios |
| Backend | Python 3.14, FastAPI, Pydantic |
| Database | PostgreSQL, with SQL written by hand through psycopg2 |
| Files | Private S3 bucket, opened through short-lived signed links |
| E-mail | Amazon SES with Jinja2 templates |
| Sign-in | Microsoft, then the app's own tokens in cookies |
| Hosting | Runs locally with uvicorn; `template.yaml` describes an AWS Lambda version |

## Backend layers

```mermaid
flowchart TB
    routes["api/routes<br/>HTTP only"] --> services["services<br/>rules and transactions"]
    chatbot["chatbot<br/>conversation"] --> services
    services --> repos["repositories<br/>SQL"]
    repos --> db[(PostgreSQL)]
```

- **Routes** read the request, find the signed-in user and call a service.
- **Services** hold the business rules and decide when to commit.
- **Repositories** hold the SQL. They use the connection the service gives them. Most never commit; a few do on purpose, such as the retry ledger.
- **The chatbot** calls the same services as the website, so both follow the same booking rules.

## Folders

```text
backend/
  api/routes/      one file per area: bookings, guests, locations, floor layouts, admin...
  services/        business rules
  repositories/    SQL
  schemas/         request and response shapes
  core/            settings, sign-in, permissions, storage, logging
  chatbot/         intent matching, menus and conversation state
  db/migrations/   Alembic baseline of the database schema
  tests/           one folder per area
frontend/src/
  app/             pages
  features/        one folder per feature: components, hooks, services, types
  lib/             shared code, such as the HTTP client
```

## Data model

```mermaid
erDiagram
    sites ||--o{ buildings : contains
    buildings ||--o{ floors : contains
    floors ||--o{ floor_layouts : "plan versions"
    floors ||--o{ seats : has
    seats ||--o{ bookings : "booked for a date"
    seats ||--o{ blocked_seats : "blocked for a period"
    app_users ||--o{ bookings : "booked for or by"
    guests ||--o{ guest_visits : makes
    guest_visits ||--o{ bookings : "may have a seat"
    bookings ||--o| bookings : "replaced by"
```

| Area | Main tables |
|---|---|
| People and access | `app_users`, `user_sessions`, `roles`, `permissions`, `teams` |
| Places | `sites`, `buildings`, `floors`, `floor_layouts`, `seats`, `amenities` |
| Bookings | `bookings`, `blocked_seats`, `guests`, `guest_visits` |
| Retry safety | `idempotent_operations` |
| Settings and history | `business_rules`, `tenant_business_rules`, `audit_logs` |
| Chatbot | `chatbot_sessions`, `chatbot_messages` |

The app can serve several organisations, called tenants. Business tables carry a `tenant_id`, which comes from the signed-in user and never from the request body.

## Roles

| Role | Can do |
|---|---|
| Employee | Book, change and cancel their own seat; find teammates |
| Facilitator | The same, plus book for colleagues and visitors |
| Front office | Check visitors in and out |
| Tenant admin | Manage places, floor plans, users, rules and all bookings |

Having a role is only half of the rule. To change a booking that already exists, you must have made it, be the person it is for, or be a tenant admin. Only front office checks visitors in and out; not even an admin can.
