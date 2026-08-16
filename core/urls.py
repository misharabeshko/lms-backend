from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView
from .views import (
    login_user, 
    register_user, 
    get_user_data,
    branch_list_create,
    branch_detail,
    branch_archive,
    subject_list_create,
    subject_detail,
    subject_archive,
    student_list_create,
    student_detail,
    student_archive,
    group_list_create,
    group_detail,
    group_archive,
    add_student_to_group,
    remove_student_from_group,
    plan_list_create,
    plan_detail,
    plan_archive,
    assign_subscription_to_student,
    get_student_subscriptions,
    teacher_schedule_report_view,
    student_attendance_report_view,
    branch_statistics_report_view
)
from .views import LessonViewSet, LessonTemplateViewSet

router = DefaultRouter()
router.register(r'lessons', LessonViewSet, basename='lesson')
router.register(r'lesson-templates', LessonTemplateViewSet, basename='lessontemplate')


urlpatterns = [
    # Auth
    path('auth/register/', register_user, name='register'),
    path('auth/login/', login_user, name='login'),
    path('auth/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('auth/me/', get_user_data, name='user_data'),

    # Branches
    path('branches/', branch_list_create, name='branch-list-create'),
    path('branches/<int:pk>/', branch_detail, name='branch-detail'),
    path('branches/<int:pk>/archive/', branch_archive, name='branch-archive'),

    # Subjects
    path('subjects/', subject_list_create, name='subject-list-create'),
    path('subjects/<int:pk>/', subject_detail, name='subject-detail'),
    path('subjects/<int:pk>/archive/', subject_archive, name='subject-archive'),

    # Students
    path('students/', student_list_create, name='student-list-create'),
    path('students/<int:pk>/', student_detail, name='student-detail'),
    path('students/<int:pk>/archive/', student_archive, name='student-archive'),
    path('students/<int:student_id>/subscriptions/', get_student_subscriptions, name='student-subscriptions'),

    # Groups
    path('groups/', group_list_create, name='group-list-create'),
    path('groups/<int:pk>/', group_detail, name='group-detail'),
    path('groups/<int:pk>/archive/', group_archive, name='group-archive'),
    path('groups/<int:pk>/add-student/', add_student_to_group, name='group-add-student'),
    path('groups/<int:pk>/remove-student/<int:student_id>/', remove_student_from_group, name='group-remove-student'),

    # Plans & Subscriptions
    path('plans/', plan_list_create, name='plan-list-create'),
    path('plans/<int:pk>/', plan_detail, name='plan-detail'),
    path('plans/<int:pk>/archive/', plan_archive, name='plan-archive'),
    path('subscriptions/assign/', assign_subscription_to_student, name='subscription-assign'),

    # --
    path('', include(router.urls)),

    # Reports
    path('reports/teacher-schedule/', teacher_schedule_report_view, name='report-teacher-schedule'),
    path('reports/student-attendance/', student_attendance_report_view, name='report-student-attendance'),
    path('reports/branch-statistics/', branch_statistics_report_view, name='report-branch-statistics'),
]