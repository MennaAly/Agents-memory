from rest_framework.pagination import CursorPagination


class ProjectCursorPagination(CursorPagination):
    page_size = 20
    ordering = ("-created_at", "-id")

class MemberCursorPagination(CursorPagination):
    page_size = 20
    ordering = ("-joined_at", "-id")
