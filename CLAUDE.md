# SeatBook

Seat booking app with a chatbot. An open-source demo and learning project.

- `backend/`: FastAPI and PostgreSQL. SQL is in `repositories/`, rules in `services/`, endpoints in `api/routes/`.
- `frontend/`: Next.js 15. Follow `frontend/AGENTS.md`.
- Backend tests: `.venv/Scripts/python.exe -m pytest backend/tests -q`. No database needed.
- Frontend checks, from `frontend/`: `npx tsc --noEmit`, `npm run lint`, `npm run build`.
- Bookings go through the idempotency ledger (`backend/services/idempotency_service.py`). Keep its lock order.

This repository is public. Before a push, check for company names, real people, server addresses and secrets, and never
describe an unfixed security problem. Example data uses `example.com` and invented names.

Commit messages: `[vedanth] Message`, no co-author line.
