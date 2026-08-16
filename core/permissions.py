from rest_framework.permissions import BasePermission
from rest_framework.exceptions import PermissionDenied
from rest_framework import permissions

class IsAdmin(BasePermission):
    """Доступ тільки для користувачів з роллю ADMIN"""
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        
        # Перевірка ролі в розшифрованому JWT
        if request.auth and 'role' in request.auth:
            return request.auth['role'] == 'ADMIN'
        
        return request.user.role == 'ADMIN'


# class IsTeacher(BasePermission):
#     """Доступ тільки для користувачів з роллю TEACHER"""
#     def has_permission(self, request, view):
#         if not request.user or not request.user.is_authenticated:
#             return False
        
#         if request.auth and 'role' in request.auth:
#             return request.auth['role'] == 'TEACHER'
        
#         return request.user.role == 'TEACHER'


class IsTeacherOrAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        # Адміністратор має повні права
        if request.user.is_staff or getattr(request.user, 'role', '') == 'ADMIN':
            return True

        # Викладач може робити безпечні запити (GET, HEAD, OPTIONS)
        # або виконувати екшн mark_attendance у ViewSet
        if getattr(request.user, 'role', '') == 'TEACHER':
            action = getattr(view, 'action', None)
            return request.method in permissions.SAFE_METHODS or action == 'mark_attendance'

        return False




# class IsBranchActive(BasePermission):
#     """Перевірка чи активна філія (для обмеження дій в архівних філіях)"""
#     def has_permission(self, request, view):
#         if not request.user or not request.user.is_authenticated:
#             return False

#         # Для безпосереднього доступу в Read-Only режимі, якщо філія в архіві
#         return True

