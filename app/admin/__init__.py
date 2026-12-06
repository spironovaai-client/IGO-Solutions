"""Admin dashboard (News, Careers and Leadership management) mounted under /admin."""

from app.admin.routes_auth import router as auth_router
from app.admin.routes_content import router as content_router
from app.admin.routes_leadership import router as leadership_router

routers = [auth_router, leadership_router, content_router]
