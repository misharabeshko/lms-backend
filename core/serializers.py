from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from .models import CustomUser, Branch, Subject, Student, Group, GroupMembership, PricingTier, SubscriptionPlan, StudentSubscription, Lesson, LessonAttendance, LessonTemplate, LessonTemplateDay, LessonStatus, LessonType
from .services import check_time_conflicts


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        token['role'] = user.role
        token['first_name'] = user.first_name
        token['last_name'] = user.last_name
        token['phone_number'] = user.phone_number
        token['branch_ids'] = list(user.branches.values_list('id', flat=True))

        return token


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomUser
        fields = ['id', 'phone_number', 'first_name', 'last_name', 'role', 'branches', 'is_active']


class LoginSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=20)
    password = serializers.CharField(write_only=True)


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=6)

    class Meta:
        model = CustomUser
        fields = ['phone_number', 'password', 'first_name', 'last_name', 'role', 'branches']

    def validate_phone_number(self, value):
        if CustomUser.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError("Користувач з таким номером телефону вже існує.")
        return value

    def create(self, validated_data):
        branches = validated_data.pop('branches', [])
        password = validated_data.pop('password')
        
        user = CustomUser.objects.create_user(password=password, **validated_data)
        if branches:
            user.branches.set(branches)
        return user
    

class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ['id', 'name', 'address', 'city', 'is_archived']
        read_only_fields = ['id']


class SubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = ['id', 'name', 'branch', 'is_archived']
        read_only_fields = ['id']

    def validate(self, attrs):
        name = attrs.get('name', getattr(self.instance, 'name', None))
        branch = attrs.get('branch', getattr(self.instance, 'branch', None))

        # Перевірка Edge Case: назва предмета має бути унікальною у філії
        query = Subject.objects.filter(name__iexact=name, branch=branch)
        if self.instance:
            query = query.exclude(pk=self.instance.pk)
        
        if query.exists():
            raise serializers.ValidationError({"name": "Предмет з такою назвою вже існує в цій філії."})

        return attrs



class StudentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Student
        fields = [
            'id', 'first_name', 'last_name', 'date_of_birth', 'phone', 'email', 'address',
            'parent_name', 'parent_phone', 'parent_email', 'parent_relationship',
            'is_active', 'branch'
        ]
        read_only_fields = ['id']


class GroupMembershipSerializer(serializers.ModelSerializer):
    student_detail = StudentSerializer(source='student', read_only=True)

    class Meta:
        model = GroupMembership
        fields = ['id', 'student', 'student_detail', 'joined_at', 'left_at', 'is_active']


class GroupSerializer(serializers.ModelSerializer):
    members = serializers.SerializerMethodField()

    class Meta:
        model = Group
        fields = ['id', 'name', 'branch', 'is_archived', 'members']
        read_only_fields = ['id']

    def get_members(self, obj):
        memberships = GroupMembership.objects.filter(group=obj, is_active=True)
        return GroupMembershipSerializer(memberships, many=True).data


class AddStudentToGroupSerializer(serializers.Serializer):
    student_id = serializers.IntegerField()





# --- SUBSCRIPTION PLAN SERIALIZERS ---

class PricingTierSerializer(serializers.ModelSerializer):
    class Meta:
        model = PricingTier
        fields = ['id', 'lessons_per_month', 'price_per_lesson']
        read_only_fields = ['id']


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    pricing_tiers = PricingTierSerializer(many=True)

    class Meta:
        model = SubscriptionPlan
        fields = ['id', 'name', 'branch', 'plan_type', 'subjects', 'is_archived', 'pricing_tiers']
        read_only_fields = ['id']

    def create(self, validated_data):
        tiers_data = validated_data.pop('pricing_tiers', [])
        subjects_data = validated_data.pop('subjects', [])
        
        plan = SubscriptionPlan.objects.create(**validated_data)
        plan.subjects.set(subjects_data)

        for tier in tiers_data:
            PricingTier.objects.create(plan=plan, **tier)

        return plan

    def update(self, instance, validated_data):
        tiers_data = validated_data.pop('pricing_tiers', None)
        subjects_data = validated_data.pop('subjects', None)

        instance.name = validated_data.get('name', instance.name)
        instance.plan_type = validated_data.get('plan_type', instance.plan_type)
        instance.is_archived = validated_data.get('is_archived', instance.is_archived)
        instance.save()

        if subjects_data is not None:
            instance.subjects.set(subjects_data)

        if tiers_data is not None:
            instance.pricing_tiers.all().delete()
            for tier in tiers_data:
                PricingTier.objects.create(plan=instance, **tier)

        return instance


class StudentSubscriptionSerializer(serializers.ModelSerializer):
    plan_detail = SubscriptionPlanSerializer(source='plan', read_only=True)
    subject_detail = SubjectSerializer(source='subject', read_only=True)

    class Meta:
        model = StudentSubscription
        fields = ['id', 'student', 'subject', 'subject_detail', 'plan', 'plan_detail', 'start_date', 'is_active']
        read_only_fields = ['id']

    def validate(self, attrs):
        student = attrs.get('student')
        subject = attrs.get('subject')
        plan = attrs.get('plan')

        # Edge Case 1: Перевірка архівності тарифного плану
        if plan.is_archived:
            raise serializers.ValidationError({"plan": "Неможливо призначити архівний тарифний план."})

        # Edge Case 2: Предмет має бути у списку предметів цього плану
        if not plan.subjects.filter(id=subject.id).exists():
            raise serializers.ValidationError({"subject": "Вибраний предмет не входить до даного тарифного плану."})

        # Перевірка: Філія студента, предмета та плану повинні збігатися
        if student.branch != plan.branch or subject.branch != plan.branch:
            raise serializers.ValidationError({"detail": "Студент, предмет та тарифний план повинні належати до однієї філії."})

        return attrs
    


class LessonAttendanceSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.full_name', read_only=True)

    class Meta:
        model = LessonAttendance
        fields = ['id', 'student', 'student_name', 'is_present', 'comment']


class LessonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lesson
        fields = '__all__'

    def validate(self, attrs):
        # 1. Отримуємо дані (з урахуванням можливого часткового оновлення PATCH)
        instance = getattr(self, 'instance', None)
        date = attrs.get('date', instance.date if instance else None)
        start_time = attrs.get('start_time', instance.start_time if instance else None)
        end_time = attrs.get('end_time', instance.end_time if instance else None)
        teacher = attrs.get('teacher', instance.teacher if instance else None)
        lesson_type = attrs.get('lesson_type', instance.lesson_type if instance else None)
        student = attrs.get('student', instance.student if instance else None)
        group = attrs.get('group', instance.group if instance else None)

        if start_time and end_time and start_time >= end_time:
            raise serializers.ValidationError({"end_time": "End time must be after start time."})

        # 2. Збираємо ID усіх студентів-учасників
        student_ids = []
        if lesson_type == LessonType.INDIVIDUAL and student:
            student_ids.append(student.id)
        elif lesson_type == LessonType.GROUP and group:
            student_ids = list(
                GroupMembership.objects.filter(group=group, is_active=True)
                .values_list('student_id', flat=True)
            )

        # 3. Перевірка конфліктів (тільки для нових уроків або якщо статус не CANCELLED)
        status = attrs.get('status', instance.status if instance else LessonStatus.SCHEDULED)
        if status != LessonStatus.CANCELLED and date and start_time and end_time and teacher:
            conflicts = check_time_conflicts(
                date=date,
                start_time=start_time,
                end_time=end_time,
                teacher_id=teacher.id,
                student_ids=student_ids,
                exclude_lesson_id=instance.id if instance else None
            )
            if conflicts:
                raise serializers.ValidationError({"non_field_errors": conflicts})

        return attrs


class LessonTemplateDaySerializer(serializers.ModelSerializer):
    class Meta:
        model = LessonTemplateDay
        # Виключаємо 'template', оскільки при створенні з шаблону воно зв'язується автоматично
        fields = ['id', 'day_of_week', 'start_time', 'end_time']

    def validate(self, attrs):
        start_time = attrs.get('start_time')
        end_time = attrs.get('end_time')
        if start_time and end_time and start_time >= end_time:
            raise serializers.ValidationError({"end_time": "End time must be after start time."})
        return attrs


class LessonTemplateSerializer(serializers.ModelSerializer):
    # Прибрано read_only=True, щоб серіалайзер приймав дані днів з тіла запиту
    days = LessonTemplateDaySerializer(many=True)

    class Meta:
        model = LessonTemplate
        fields = '__all__'

    def validate(self, attrs):
        start_date = attrs.get('start_date')
        end_date = attrs.get('end_date')
        if start_date and end_date and start_date > end_date:
            raise serializers.ValidationError({"end_date": "End date must be after start date."})
        return attrs

    def create(self, validated_data):
        # Витягуємо масив днів перед створенням самого шаблону
        days_data = validated_data.pop('days', [])
        
        # Створюємо екземпляр LessonTemplate
        template = LessonTemplate.objects.create(**validated_data)
        
        # Створюємо зв'язані об'єкти LessonTemplateDay
        for day_data in days_data:
            LessonTemplateDay.objects.create(template=template, **day_data)
            
        return template

    def update(self, instance, validated_data):
        days_data = validated_data.pop('days', None)

        # Оновлюємо поля шаблону
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # Якщо передано масив днів, перезаписуємо їх
        if days_data is not None:
            instance.days.all().delete()
            for day_data in days_data:
                LessonTemplateDay.objects.create(template=instance, **day_data)

        return instance



# 4.9. Reporting

class TeacherScheduleReportSerializer(serializers.ModelSerializer):
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    participant_name = serializers.SerializerMethodField()

    class Meta:
        model = Lesson
        fields = ['id', 'date', 'start_time', 'end_time', 'subject', 'subject_name', 'lesson_type', 'participant_name', 'status']

    def get_participant_name(self, obj):
        if obj.student:
            return f"Student: {obj.student.first_name} {obj.student.last_name}".strip()
        return ""


class StudentAttendanceHistorySerializer(serializers.ModelSerializer):
    lesson_date = serializers.DateField(source='lesson.date', read_only=True)
    start_time = serializers.TimeField(source='lesson.start_time', read_only=True)
    subject_name = serializers.CharField(source='lesson.subject.name', read_only=True)
    teacher_name = serializers.CharField(source='lesson.teacher.full_name', read_only=True)

    class Meta:
        model = LessonAttendance
        fields = ['id', 'lesson_id', 'lesson_date', 'start_time', 'subject_name', 'teacher_name', 'is_present', 'comment']


