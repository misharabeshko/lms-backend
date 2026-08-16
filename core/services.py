import datetime
from django.db.models import Q, Count
from django.utils import timezone
from datetime import datetime, date, timedelta
from .models import Lesson, LessonType, LessonStatus, GroupMembership, LessonAttendance, Student


def check_time_conflicts(date, start_time, end_time, teacher_id, student_ids, exclude_lesson_id=None):
    """
    Перевіряє наявність конфліктів у розкладі для викладача та студентів.
    """
    conflicts = []

    overlapping_lessons = Lesson.objects.filter(
        date=date,
        status__in=[LessonStatus.SCHEDULED, LessonStatus.COMPLETED],
        start_time__lt=end_time,
        end_time__gt=start_time,
    )

    if exclude_lesson_id:
        overlapping_lessons = overlapping_lessons.exclude(id=exclude_lesson_id)

    # 1. Перевірка викладача
    if overlapping_lessons.filter(teacher_id=teacher_id).exists():
        conflicts.append("Викладач вже має урок у цей час.")

    # 2. Перевірка студентів
    if student_ids:
        student_conflicts = overlapping_lessons.filter(
            Q(student_id__in=student_ids) | 
            Q(group__memberships__student_id__in=student_ids, group__memberships__is_active=True)
        ).exists()
        
        if student_conflicts:
            conflicts.append("Один або декілька студентів вже мають урок у цей час.")

    return conflicts


def generate_lessons_from_template(template):
    """
    Автоматично генерує окремі екземпляри Lesson на всі дні періоду.
    """
    days_map = {d.day_of_week: d for d in template.days.all()}
    current_date = template.start_date
    created_lessons = []
    skipped_conflicts = []

    while current_date <= template.end_date:
        weekday = current_date.weekday()
        if weekday in days_map:
            day_spec = days_map[weekday]
            
            if template.lesson_type == LessonType.INDIVIDUAL:
                student_ids = [template.student_id] if template.student_id else []
            else:
                student_ids = list(
                    GroupMembership.objects.filter(group=template.group, is_active=True)
                    .values_list('student_id', flat=True)
                )

            conflicts = check_time_conflicts(
                date=current_date,
                start_time=day_spec.start_time,
                end_time=day_spec.end_time,
                teacher_id=template.teacher_id,
                student_ids=student_ids
            )

            if conflicts:
                skipped_conflicts.append({
                    'date': str(current_date),
                    'reasons': conflicts
                })
            else:
                lesson = Lesson.objects.create(
                    lesson_type=template.lesson_type,
                    subject=template.subject,
                    teacher=template.teacher,
                    student=template.student,
                    group=template.group,
                    date=current_date,
                    start_time=day_spec.start_time,
                    end_time=day_spec.end_time,
                    status=LessonStatus.SCHEDULED,
                    template=template
                )
                created_lessons.append(lesson)

        current_date += timedelta(days=1)

    return created_lessons, skipped_conflicts




def get_teacher_schedule_data(teacher_id, start_date=None, end_date=None):
    queryset = Lesson.objects.filter(teacher_id=teacher_id).select_related(
        'subject', 'student', 'group'
    ).order_by('date', 'start_time')

    if start_date:
        queryset = queryset.filter(date__gte=start_date)
    if end_date:
        queryset = queryset.filter(date__lte=end_date)

    return queryset


def get_student_attendance_data(student_id, start_date=None, end_date=None, subject_id=None):
    # Отримуємо всі записи відвідуваності студента
    attendance_qs = LessonAttendance.objects.filter(student_id=student_id).select_related(
        'lesson', 'lesson__subject', 'lesson__teacher'
    ).order_by('-lesson__date', '-lesson__start_time')

    if start_date:
        attendance_qs = attendance_qs.filter(lesson__date__gte=start_date)
    if end_date:
        attendance_qs = attendance_qs.filter(lesson__date__lte=end_date)
    if subject_id:
        attendance_qs = attendance_qs.filter(lesson__subject_id=subject_id)

    # Розрахунок підсумкової статистики
    total_lessons = attendance_qs.count()
    attended_lessons = attendance_qs.filter(is_present=True).count()
    missed_lessons = total_lessons - attended_lessons

    attendance_percentage = round((attended_lessons / total_lessons * 100), 2) if total_lessons > 0 else 0.0

    return {
        "summary": {
            "total_lessons": total_lessons,
            "attended_lessons": attended_lessons,
            "missed_lessons": missed_lessons,
            "attendance_percentage": attendance_percentage
        },
        "history": attendance_qs
    }


def get_branch_statistics_data(branch_id, start_date=None, end_date=None):
    # 1. Кількість активних студентів у філіалі
    active_students_count = Student.objects.filter(
        group_memberships__group__branch_id=branch_id,
        group_memberships__is_active=True
    ).distinct().count()

    # 2. Уроки за період у цьому філіалі
    lessons_qs = Lesson.objects.filter(subject__branch_id=branch_id)
    if start_date:
        lessons_qs = lessons_qs.filter(date__gte=start_date)
    if end_date:
        lessons_qs = lessons_qs.filter(date__lte=end_date)

    lesson_stats = lessons_qs.aggregate(
        total=Count('id'),
        completed=Count('id', filter=Q(status=LessonStatus.COMPLETED)),
        cancelled=Count('id', filter=Q(status=LessonStatus.CANCELLED)),
        scheduled=Count('id', filter=Q(status=LessonStatus.SCHEDULED))
    )

    # 3. Відсоток відвідуваності по проведених уроках філіалу
    attendance_qs = LessonAttendance.objects.filter(lesson__subject__branch_id=branch_id)
    if start_date:
        attendance_qs = attendance_qs.filter(lesson__date__gte=start_date)
    if end_date:
        attendance_qs = attendance_qs.filter(lesson__date__lte=end_date)

    total_records = attendance_qs.count()
    present_records = attendance_qs.filter(is_present=True).count()
    overall_attendance_percentage = round((present_records / total_records * 100), 2) if total_records > 0 else 0.0

    return {
        "branch_id": branch_id,
        "period": {
            "start_date": start_date,
            "end_date": end_date
        },
        "active_students_count": active_students_count,
        "lessons_summary": {
            "total": lesson_stats['total'],
            "completed": lesson_stats['completed'],
            "cancelled": lesson_stats['cancelled'],
            "scheduled": lesson_stats['scheduled']
        },
        "overall_attendance_percentage": overall_attendance_percentage
    }

