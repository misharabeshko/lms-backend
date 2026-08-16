from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


class CustomUserManager(BaseUserManager):
    def create_user(self, phone_number, password=None, **extra_fields):
        if not phone_number:
            raise ValueError('Номер телефону є обовʼязковим')
        
        user = self.model(phone_number=phone_number, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone_number, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'ADMIN')
        return self.create_user(phone_number, password, **extra_fields)


class Branch(models.Model):
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=255, blank=True, default='')
    city = models.CharField(max_length=100, blank=True, default='')
    is_archived = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.name} ({self.city})"

    def has_active_relations(self):
        has_students = hasattr(self, 'students') and self.students.filter(is_active=True).exists()
        has_lessons = hasattr(self, 'lessons') and self.lessons.filter(status='SCHEDULED').exists()
        return has_students or has_lessons


class Subject(models.Model):
    name = models.CharField(max_length=150)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='subjects')
    is_archived = models.BooleanField(default=False)

    class Meta:
        unique_together = ('name', 'branch')

    def __str__(self):
        return f"{self.name} - {self.branch.name}"


class Student(models.Model):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    date_of_birth = models.DateField(null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    address = models.CharField(max_length=255, blank=True, default='')

    parent_name = models.CharField(max_length=150, blank=True, default='')
    parent_phone = models.CharField(max_length=20, blank=True, default='')
    parent_email = models.EmailField(blank=True, default='')
    parent_relationship = models.CharField(max_length=50, blank=True, default='')

    is_active = models.BooleanField(default=True)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='students')

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.branch.name})"


class Group(models.Model):
    name = models.CharField(max_length=100)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='groups')
    is_archived = models.BooleanField(default=False)
    
    students = models.ManyToManyField(
        Student, 
        through='GroupMembership', 
        related_name='groups', 
        blank=True
    )

    def __str__(self):
        return f"{self.name} ({self.branch.name})"


class GroupMembership(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='memberships')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='group_memberships')
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = ('group', 'student')


# -- Subscriptions --

class SubscriptionPlan(models.Model):
    TYPE_CHOICES = (
        ('INDIVIDUAL', 'Individual'),
        ('GROUP', 'Group'),
    )

    name = models.CharField(max_length=150)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='subscription_plans')
    plan_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='GROUP')
    subjects = models.ManyToManyField(Subject, related_name='subscription_plans')
    is_archived = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.name} ({self.get_plan_type_display()}) - {self.branch.name}"


class PricingTier(models.Model):
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.CASCADE, related_name='pricing_tiers')
    lessons_per_month = models.PositiveIntegerField()
    price_per_lesson = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        unique_together = ('plan', 'lessons_per_month')
        ordering = ['lessons_per_month']

    def __str__(self):
        return f"{self.plan.name}: {self.lessons_per_month} lessons @ {self.price_per_lesson}/lesson"


class StudentSubscription(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='subscriptions')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='student_subscriptions')
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.CASCADE, related_name='student_subscriptions')
    start_date = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = ('student', 'subject')

    def __str__(self):
        return f"{self.student.first_name} {self.student.last_name} - {self.subject.name} ({self.plan.name})"


class CustomUser(AbstractBaseUser, PermissionsMixin):
    ROLE_CHOICES = (
        ('ADMIN', 'Admin'),
        ('TEACHER', 'Teacher'),
    )

    phone_number = models.CharField(max_length=20, unique=True)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='TEACHER')
    
    branches = models.ManyToManyField(Branch, blank=True, related_name='users')

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects = CustomUserManager()

    USERNAME_FIELD = 'phone_number'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    def __str__(self):
        return f"{self.phone_number} ({self.get_role_display()}: {self.first_name} {self.last_name})"


# --- Lesson Scheduling && Attendance ---

class LessonStatus(models.TextChoices):
    SCHEDULED = 'SCHEDULED', _('Scheduled')
    COMPLETED = 'COMPLETED', _('Completed')
    CANCELLED = 'CANCELLED', _('Cancelled')


class LessonType(models.TextChoices):
    INDIVIDUAL = 'INDIVIDUAL', _('Individual')
    GROUP = 'GROUP', _('Group')


class Lesson(models.Model):
    lesson_type = models.CharField(max_length=10, choices=LessonType.choices)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name='lessons')
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='lessons')
    
    student = models.ForeignKey(Student, on_delete=models.PROTECT, null=True, blank=True, related_name='individual_lessons')
    group = models.ForeignKey(Group, on_delete=models.PROTECT, null=True, blank=True, related_name='group_lessons')
    
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    
    status = models.CharField(max_length=10, choices=LessonStatus.choices, default=LessonStatus.SCHEDULED)
    template = models.ForeignKey('LessonTemplate', on_delete=models.SET_NULL, null=True, blank=True, related_name='generated_lessons')
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['date', 'start_time']

    def clean(self):
        if self.start_time >= self.end_time:
            raise ValidationError({'end_time': _('End time must be after start time.')})

        if self.lesson_type == LessonType.INDIVIDUAL and not self.student:
            raise ValidationError({'student': _('Individual lesson requires a student.')})
        if self.lesson_type == LessonType.GROUP and not self.group:
            raise ValidationError({'group': _('Group lesson requires a group.')})


class LessonAttendance(models.Model):
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name='attendances')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='attendances')
    is_present = models.BooleanField(default=False)
    comment = models.TextField(blank=True, default='')

    class Meta:
        unique_together = ('lesson', 'student')


class LessonTemplate(models.Model):
    lesson_type = models.CharField(max_length=10, choices=LessonType.choices)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    
    student = models.ForeignKey(Student, on_delete=models.PROTECT, null=True, blank=True)
    group = models.ForeignKey(Group, on_delete=models.PROTECT, null=True, blank=True)
    
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)


class WeekDay(models.IntegerChoices):
    MONDAY = 0, _('Monday')
    TUESDAY = 1, _('Tuesday')
    WEDNESDAY = 2, _('Wednesday')
    THURSDAY = 3, _('Thursday')
    FRIDAY = 4, _('Friday')
    SATURDAY = 5, _('Saturday')
    SUNDAY = 6, _('Sunday')


class LessonTemplateDay(models.Model):
    template = models.ForeignKey(LessonTemplate, on_delete=models.CASCADE, related_name='days')
    day_of_week = models.IntegerField(choices=WeekDay.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        unique_together = ('template', 'day_of_week')