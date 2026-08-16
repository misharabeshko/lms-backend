from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework import viewsets, status, permissions
from rest_framework.views import APIView
from rest_framework.exceptions import PermissionDenied, ValidationError
from django.contrib.auth import authenticate
from drf_spectacular.utils import extend_schema, OpenApiResponse, OpenApiParameter
from drf_spectacular.types import OpenApiTypes
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError


from .models import Branch, Subject, Student, Group, GroupMembership, SubscriptionPlan, StudentSubscription, Lesson, LessonAttendance, LessonStatus, LessonType, LessonTemplate
from .permissions import IsAdmin, IsTeacherOrAdmin
from .services import generate_lessons_from_template, get_student_attendance_data, get_teacher_schedule_data, get_branch_statistics_data
from .serializers import (
    CustomTokenObtainPairSerializer, 
    RegisterSerializer,     
    UserSerializer, 
    LoginSerializer,
    BranchSerializer,
    SubjectSerializer,
    StudentSerializer,
    GroupSerializer,
    AddStudentToGroupSerializer,
    SubscriptionPlanSerializer,
    StudentSubscriptionSerializer,
    LessonSerializer,
    LessonAttendanceSerializer,
    LessonTemplateSerializer,
    TeacherScheduleReportSerializer,
    StudentAttendanceHistorySerializer
    )

def get_tokens_for_user(user):
    refresh = CustomTokenObtainPairSerializer.get_token(user)
    return {
        'refresh': str(refresh),
        'access': str(refresh.access_token),
    }

# Реєстрація користувача (тільки для ADMIN або при первинному налаштуванні)
@extend_schema(
    request=RegisterSerializer,
    responses={201: UserSerializer, 400: OpenApiResponse(description='Помилка валідації')}
)
@api_view(['POST'])
@permission_classes([AllowAny])
def register_user(request):
    serializer = RegisterSerializer(data=request.data)
    if serializer.is_valid():
        user = serializer.save()
        tokens = get_tokens_for_user(user)
        return Response({
            'tokens': tokens,
            'user': UserSerializer(user).data
        }, status=status.HTTP_201_CREATED)
    
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# Вхід (Логін за номером телефону)
@extend_schema(
    request=LoginSerializer,
    responses={200: OpenApiResponse(description='Успішний вхід'), 401: OpenApiResponse(description='Невірний номер телефону або пароль.')}
)
@api_view(['POST'])
@permission_classes([AllowAny])
def login_user(request):
    phone_number = request.data.get('phone_number')
    password = request.data.get('password')

    user = authenticate(phone_number=phone_number, password=password)

    # Безпека за ТЗ: Якщо користувач неактивний або дані невірні — однакова помилка
    if user is None or not user.is_active:
        return Response(
            {'detail': 'Невірний номер телефону або пароль.'}, 
            status=status.HTTP_401_UNAUTHORIZED
        )

    tokens = get_tokens_for_user(user)
    return Response({
        'tokens': tokens,
        'user': UserSerializer(user).data
    }, status=status.HTTP_200_OK)


# Отримання даних про поточного користувача
@extend_schema(responses={200: UserSerializer})
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_user_data(request):
    serializer = UserSerializer(request.user)
    return Response(serializer.data)





# --- BRANCH VIEWS ---
@extend_schema(
    methods=['GET'],
    parameters=[
        OpenApiParameter('include_archived', type=bool, description='Включити архівні філії у список')
    ],
    responses={200: BranchSerializer(many=True)}
)
@extend_schema(
    methods=['POST'],
    request=BranchSerializer,
    responses={201: BranchSerializer, 400: OpenApiResponse(description='Помилка валідації')}
)
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def branch_list_create(request):
    # GET: Списковий вивід тільки тих філій, до яких прив'язаний адмін
    if request.method == 'GET':
        user_branches = request.user.branches.all()
        
        # За замовчуванням приховуємо архівні філії з основних списків
        include_archived = request.query_params.get('include_archived', 'false').lower() == 'true'
        if not include_archived:
            user_branches = user_branches.filter(is_archived=False)

        serializer = BranchSerializer(user_branches, many=True)
        return Response(serializer.data)

    # POST: Створення нової філії та автоматична прив'язка до адміна, який її створив
    elif request.method == 'POST':
        serializer = BranchSerializer(data=request.data)
        if serializer.is_valid():
            branch = serializer.save()
            request.user.branches.add(branch)  # Автоматична прив'язка до творця
            return Response(BranchSerializer(branch).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(methods=['GET'], responses={200: BranchSerializer, 404: OpenApiResponse(description='Філію не знайдено')})
@extend_schema(methods=['PUT'], request=BranchSerializer, responses={200: BranchSerializer})
@extend_schema(methods=['DELETE'], responses={204: OpenApiResponse(description='Видалено успішно')})
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([IsAuthenticated, IsAdmin])
def branch_detail(request, pk):
    try:
        # Перевірка Edge Case: Адмін бачить тільки призначені йому філії
        branch = request.user.branches.get(pk=pk)
    except Branch.DoesNotExist:
        return Response({'detail': 'Філію не знайдено або у вас немає до неї доступу.'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        serializer = BranchSerializer(branch)
        return Response(serializer.data)

    elif request.method == 'PUT':
        serializer = BranchSerializer(branch, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    elif request.method == 'DELETE':
        # Перевірка Edge Case: Не можна видалити філію з активними студентами чи уроками
        if branch.has_active_relations():
            return Response(
                {'detail': 'Неможливо видалити філію, яка має активних студентів або уроки. Використайте архівування.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        branch.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(responses={200: BranchSerializer})
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def branch_archive(request, pk):
    try:
        branch = request.user.branches.get(pk=pk)
    except Branch.DoesNotExist:
        return Response({'detail': 'Філію не знайдено або у вас немає до неї доступу.'}, status=status.HTTP_404_NOT_FOUND)

    branch.is_archived = True
    branch.save()
    return Response(BranchSerializer(branch).data, status=status.HTTP_200_OK)






# --- SUBJECT VIEWS ---

@extend_schema(
    methods=['GET'],
    parameters=[
        OpenApiParameter('branch_id', type=int, description='Фільтрація по ID філії', required=False),
        OpenApiParameter('include_archived', type=bool, description='Включити архівні предмети у список')
    ],
    responses={200: SubjectSerializer(many=True)}
)
@extend_schema(
    methods=['POST'],
    request=SubjectSerializer,
    responses={201: SubjectSerializer, 400: OpenApiResponse(description='Помилка валідації')}
)
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def subject_list_create(request):
    if request.method == 'GET':
        user_branches = request.user.branches.all()
        subjects = Subject.objects.filter(branch__in=user_branches)

        branch_id = request.query_params.get('branch_id')
        if branch_id:
            subjects = subjects.filter(branch_id=branch_id)

        include_archived = request.query_params.get('include_archived', 'false').lower() == 'true'
        if not include_archived:
            subjects = subjects.filter(is_archived=False)

        serializer = SubjectSerializer(subjects, many=True)
        return Response(serializer.data)

    elif request.method == 'POST':
        branch_id = request.data.get('branch')
        if not request.user.branches.filter(id=branch_id).exists():
            return Response({'detail': 'Ви не можете створювати предмети для цієї філії.'}, status=status.HTTP_403_FORBIDDEN)

        serializer = SubjectSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(methods=['GET'], responses={200: SubjectSerializer, 404: OpenApiResponse(description='Предмет не знайдено')})
@extend_schema(methods=['PUT'], request=SubjectSerializer, responses={200: SubjectSerializer})
@extend_schema(methods=['DELETE'], responses={204: OpenApiResponse(description='Видалено успішно')})
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([IsAuthenticated, IsAdmin])
def subject_detail(request, pk):
    try:
        subject = Subject.objects.get(pk=pk, branch__in=request.user.branches.all())
    except Subject.DoesNotExist:
        return Response({'detail': 'Предмет не знайдено або у вас немає до нього доступу.'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        serializer = SubjectSerializer(subject)
        return Response(serializer.data)

    elif request.method == 'PUT':
        serializer = SubjectSerializer(subject, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    elif request.method == 'DELETE':
        subject.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(responses={200: SubjectSerializer})
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def subject_archive(request, pk):
    try:
        subject = Subject.objects.get(pk=pk, branch__in=request.user.branches.all())
    except Subject.DoesNotExist:
        return Response({'detail': 'Предмет не знайдено або у вас немає до нього доступу.'}, status=status.HTTP_404_NOT_FOUND)

    subject.is_archived = True
    subject.save()
    return Response(SubjectSerializer(subject).data, status=status.HTTP_200_OK)




# --- STUDENT VIEWS ---

@extend_schema(
    methods=['GET'],
    parameters=[
        OpenApiParameter('search', type=str, description='Пошук по імені або прізвищу'),
        OpenApiParameter('branch_id', type=int),
        OpenApiParameter('group_id', type=int),
        OpenApiParameter('is_active', type=bool)
    ],
    responses={200: StudentSerializer(many=True)}
)
@extend_schema(methods=['POST'], request=StudentSerializer, responses={201: StudentSerializer})
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def student_list_create(request):
    if request.method == 'GET':
        students = Student.objects.filter(branch__in=request.user.branches.all())

        search = request.query_params.get('search')
        if search:
            students = students.filter(Q(first_name__icontains=search) | Q(last_name__icontains=search))

        branch_id = request.query_params.get('branch_id')
        if branch_id:
            students = students.filter(branch_id=branch_id)

        group_id = request.query_params.get('group_id')
        if group_id:
            students = students.filter(groups__id=group_id)

        is_active = request.query_params.get('is_active')
        if is_active is not None:
            students = students.filter(is_active=is_active.lower() == 'true')

        return Response(StudentSerializer(students, many=True).data)

    elif request.method == 'POST':
        branch_id = request.data.get('branch')
        if not request.user.branches.filter(id=branch_id).exists():
            return Response({'detail': 'Немає доступу до цієї філії.'}, status=status.HTTP_403_FORBIDDEN)
        
        serializer = StudentSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(methods=['GET'], responses={200: StudentSerializer})
@extend_schema(methods=['PUT'], request=StudentSerializer, responses={200: StudentSerializer})
@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated, IsAdmin])
def student_detail(request, pk):
    try:
        student = Student.objects.get(pk=pk, branch__in=request.user.branches.all())
    except Student.DoesNotExist:
        return Response({'detail': 'Студента не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        return Response(StudentSerializer(student).data)
    elif request.method == 'PUT':
        serializer = StudentSerializer(student, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(responses={200: StudentSerializer})
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def student_archive(request, pk):
    try:
        student = Student.objects.get(pk=pk, branch__in=request.user.branches.all())
    except Student.DoesNotExist:
        return Response({'detail': 'Студента не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    student.is_active = False
    student.save()
    return Response(StudentSerializer(student).data)




# --- GROUP VIEWS ---

@extend_schema(
    methods=['GET'],
    parameters=[
        OpenApiParameter('branch_id', type=int),
        OpenApiParameter('include_archived', type=bool)
    ],
    responses={200: GroupSerializer(many=True)}
)
@extend_schema(methods=['POST'], request=GroupSerializer, responses={201: GroupSerializer})
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def group_list_create(request):
    if request.method == 'GET':
        groups = Group.objects.filter(branch__in=request.user.branches.all())
        branch_id = request.query_params.get('branch_id')
        if branch_id:
            groups = groups.filter(branch_id=branch_id)
        if request.query_params.get('include_archived', 'false').lower() != 'true':
            groups = groups.filter(is_archived=False)
        return Response(GroupSerializer(groups, many=True).data)

    elif request.method == 'POST':
        branch_id = request.data.get('branch')
        if not request.user.branches.filter(id=branch_id).exists():
            return Response({'detail': 'Немає доступу до цієї філії.'}, status=status.HTTP_403_FORBIDDEN)
        
        serializer = GroupSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(methods=['GET'], responses={200: GroupSerializer})
@extend_schema(methods=['PUT'], request=GroupSerializer, responses={200: GroupSerializer})
@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated, IsAdmin])
def group_detail(request, pk):
    try:
        group = Group.objects.get(pk=pk, branch__in=request.user.branches.all())
    except Group.DoesNotExist:
        return Response({'detail': 'Групу не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        return Response(GroupSerializer(group).data)
    elif request.method == 'PUT':
        serializer = GroupSerializer(group, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(responses={200: GroupSerializer})
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def group_archive(request, pk):
    try:
        group = Group.objects.get(pk=pk, branch__in=request.user.branches.all())
    except Group.DoesNotExist:
        return Response({'detail': 'Групу не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    group.is_archived = True
    group.save()
    return Response(GroupSerializer(group).data)


@extend_schema(request=AddStudentToGroupSerializer, responses={200: OpenApiResponse(description='Студента додано')})
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def add_student_to_group(request, pk):
    try:
        group = Group.objects.get(pk=pk, branch__in=request.user.branches.all())
    except Group.DoesNotExist:
        return Response({'detail': 'Групу не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    student_id = request.data.get('student_id')
    try:
        student = Student.objects.get(pk=student_id)
    except Student.DoesNotExist:
        return Response({'detail': 'Студента не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    # Перевірка Edge Case: Студент повинен бути з тієї ж філії
    if student.branch != group.branch:
        return Response({'detail': 'Неможливо додати студента з іншої філії.'}, status=status.HTTP_400_BAD_REQUEST)

    membership, created = GroupMembership.objects.get_or_create(
        group=group,
        student=student,
        defaults={'is_active': True}
    )

    if not created and not membership.is_active:
        membership.is_active = True
        membership.left_at = None
        membership.save()

    return Response(GroupSerializer(group).data, status=status.HTTP_200_OK)


@extend_schema(responses={200: OpenApiResponse(description='Студента виключено')})
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def remove_student_from_group(request, pk, student_id):
    try:
        membership = GroupMembership.objects.get(group_id=pk, student_id=student_id, is_active=True)
    except GroupMembership.DoesNotExist:
        return Response({'detail': 'Запис про членство не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    # Фіксація дати виходу при збереженні історії
    membership.is_active = False
    membership.left_at = timezone.now()
    membership.save()

    return Response({'detail': 'Студента успішно виключено з групи.'}, status=status.HTTP_200_OK)




# --- SUBSCRIPTION PLAN VIEWS ---

@extend_schema(
    methods=['GET'],
    parameters=[OpenApiParameter('branch_id', type=int), OpenApiParameter('include_archived', type=bool)],
    responses={200: SubscriptionPlanSerializer(many=True)}
)
@extend_schema(methods=['POST'], request=SubscriptionPlanSerializer, responses={201: SubscriptionPlanSerializer})
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def plan_list_create(request):
    if request.method == 'GET':
        plans = SubscriptionPlan.objects.filter(branch__in=request.user.branches.all())
        branch_id = request.query_params.get('branch_id')
        if branch_id:
            plans = plans.filter(branch_id=branch_id)
        if request.query_params.get('include_archived', 'false').lower() != 'true':
            plans = plans.filter(is_archived=False)
        return Response(SubscriptionPlanSerializer(plans, many=True).data)

    elif request.method == 'POST':
        branch_id = request.data.get('branch')
        if not request.user.branches.filter(id=branch_id).exists():
            return Response({'detail': 'Немає доступу до цієї філії.'}, status=status.HTTP_403_FORBIDDEN)
        
        serializer = SubscriptionPlanSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(methods=['GET'], responses={200: SubscriptionPlanSerializer})
@extend_schema(methods=['PUT'], request=SubscriptionPlanSerializer, responses={200: SubscriptionPlanSerializer})
@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated, IsAdmin])
def plan_detail(request, pk):
    try:
        plan = SubscriptionPlan.objects.get(pk=pk, branch__in=request.user.branches.all())
    except SubscriptionPlan.DoesNotExist:
        return Response({'detail': 'Тарифний план не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        return Response(SubscriptionPlanSerializer(plan).data)
    elif request.method == 'PUT':
        serializer = SubscriptionPlanSerializer(plan, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(responses={200: SubscriptionPlanSerializer})
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def plan_archive(request, pk):
    try:
        plan = SubscriptionPlan.objects.get(pk=pk, branch__in=request.user.branches.all())
    except SubscriptionPlan.DoesNotExist:
        return Response({'detail': 'Тарифний план не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    plan.is_archived = True
    plan.save()
    return Response(SubscriptionPlanSerializer(plan).data)




# --- STUDENT SUBSCRIPTION ASSIGNMENT VIEWS ---

@extend_schema(request=StudentSubscriptionSerializer, responses={201: StudentSubscriptionSerializer})
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsAdmin])
def assign_subscription_to_student(request):
    serializer = StudentSubscriptionSerializer(data=request.data)
    if serializer.is_valid():
        # Оновлення існуючої передплати на предмет або створення нової
        subscription, created = StudentSubscription.objects.update_or_create(
            student=serializer.validated_data['student'],
            subject=serializer.validated_data['subject'],
            defaults={
                'plan': serializer.validated_data['plan'],
                'start_date': serializer.validated_data['start_date'],
                'is_active': True
            }
        )
        return Response(StudentSubscriptionSerializer(subscription).data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(responses={200: StudentSubscriptionSerializer(many=True)})
@api_view(['GET'])
@permission_classes([IsAuthenticated, IsAdmin])
def get_student_subscriptions(request, student_id):
    try:
        student = Student.objects.get(pk=student_id, branch__in=request.user.branches.all())
    except Student.DoesNotExist:
        return Response({'detail': 'Студента не знайдено.'}, status=status.HTTP_404_NOT_FOUND)

    subscriptions = StudentSubscription.objects.filter(student=student, is_active=True)
    return Response(StudentSubscriptionSerializer(subscriptions, many=True).data)




# --- Lesson ---
class LessonTemplateViewSet(viewsets.ModelViewSet):
    queryset = LessonTemplate.objects.all()
    serializer_class = LessonTemplateSerializer
    permission_classes = [IsTeacherOrAdmin]

    @action(detail=True, methods=['post'], url_path='generate-lessons')
    def generate(self, request, pk=None):
        template = self.get_object()
        created_lessons, skipped_conflicts = generate_lessons_from_template(template)
        
        return Response({
            "message": f"Successfully created {len(created_lessons)} lessons.",
            "created_count": len(created_lessons),
            "skipped_conflicts": skipped_conflicts
        }, status=status.HTTP_201_CREATED)


class LessonViewSet(viewsets.ModelViewSet):
    queryset = Lesson.objects.all()
    serializer_class = LessonSerializer
    permission_classes = [IsTeacherOrAdmin]

    def get_queryset(self):
        user = self.request.user
        queryset = super().get_queryset()

        if getattr(user, 'role', '') == 'TEACHER':
            queryset = queryset.filter(teacher=user)

        date_param = self.request.query_params.get('date')
        if date_param:
            queryset = queryset.filter(date=date_param)

        return queryset

    @action(detail=True, methods=['get', 'post'], url_path='attendance')
    def mark_attendance(self, request, pk=None):
        lesson = self.get_object()

        if lesson.status == LessonStatus.CANCELLED:
            raise ValidationError("Cannot mark attendance for a cancelled lesson.")

        if getattr(request.user, 'role', '') == 'TEACHER' and lesson.teacher != request.user:
            raise PermissionDenied("You can only mark attendance for your own lessons.")

        if request.method == 'GET':
            attendances = lesson.attendances.all()
            serializer = LessonAttendanceSerializer(attendances, many=True)
            return Response(serializer.data)

        if request.method == 'POST':
            records = request.data if isinstance(request.data, list) else [request.data]
            
            if lesson.lesson_type == LessonType.INDIVIDUAL:
                valid_student_ids = {lesson.student_id}
            else:
                valid_student_ids = set(
                    GroupMembership.objects.filter(group=lesson.group, is_active=True)
                    .values_list('student_id', flat=True)
                )

            updated_records = []
            for item in records:
                student_id = item.get('student')
                if student_id not in valid_student_ids:
                    raise ValidationError(f"Student ID {student_id} is not a member of this lesson.")

                attendance, _ = LessonAttendance.objects.update_or_create(
                    lesson=lesson,
                    student_id=student_id,
                    defaults={
                        'is_present': item.get('is_present', False),
                        'comment': item.get('comment', '')
                    }
                )
                updated_records.append(attendance)

            lesson.status = LessonStatus.COMPLETED
            lesson.save()

            serializer = LessonAttendanceSerializer(updated_records, many=True)
            return Response(serializer.data, status=status.HTTP_200_OK)


# --- Reporting ---

@extend_schema(
    summary="Отримати звіт з розкладу викладача",
    description="Повертає список уроків викладача. Викладач бачить тільки свій розклад. Адмін має вказати teacher_id.",
    parameters=[
        OpenApiParameter(
            name='teacher_id',
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            required=False,
            description="ID викладача (обов'язково для Адміністратора)"
        ),
        OpenApiParameter(
            name='start_date',
            type=OpenApiTypes.DATE,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Початкова дата фільтрації (YYYY-MM-DD)"
        ),
        OpenApiParameter(
            name='end_date',
            type=OpenApiTypes.DATE,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Кінцева дата фільтрації (YYYY-MM-DD)"
        ),
    ],
    responses={200: TeacherScheduleReportSerializer(many=True)}
)
@api_view(['GET'])
@permission_classes([IsTeacherOrAdmin])
def teacher_schedule_report_view(request):
    user = request.user
    teacher_id = request.query_params.get('teacher_id')

    if getattr(user, 'role', '') == 'TEACHER':
        target_teacher_id = user.id
    else:
        if not teacher_id:
            raise ValidationError({"teacher_id": "Admin must provide teacher_id query parameter."})
        target_teacher_id = teacher_id

    start_date = request.query_params.get('start_date')
    end_date = request.query_params.get('end_date')

    lessons = get_teacher_schedule_data(target_teacher_id, start_date, end_date)
    serializer = TeacherScheduleReportSerializer(lessons, many=True)
    return Response(serializer.data, status=status.HTTP_200_OK)


@extend_schema(
    summary="Отримати звіт з відвідуваності студента",
    parameters=[
        OpenApiParameter(
            name='student_id',
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            required=True,
            description="ID студента"
        ),
        OpenApiParameter(
            name='start_date',
            type=OpenApiTypes.DATE,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Початкова дата (YYYY-MM-DD)"
        ),
        OpenApiParameter(
            name='end_date',
            type=OpenApiTypes.DATE,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Кінцева дата (YYYY-MM-DD)"
        ),
        OpenApiParameter(
            name='subject_id',
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            required=False,
            description="ID предмета"
        ),
    ],
    # Оскільки відповідь містить і summary, і history:
    responses={200: OpenApiTypes.OBJECT}
)
@api_view(['GET'])
@permission_classes([IsAdmin])
def student_attendance_report_view(request):
    student_id = request.query_params.get('student_id')
    if not student_id:
        raise ValidationError({"student_id": "student_id query parameter is required."})

    start_date = request.query_params.get('start_date')
    end_date = request.query_params.get('end_date')
    subject_id = request.query_params.get('subject_id')

    report_data = get_student_attendance_data(
        student_id=student_id,
        start_date=start_date,
        end_date=end_date,
        subject_id=subject_id
    )

    history_serializer = StudentAttendanceHistorySerializer(report_data['history'], many=True)

    return Response({
        "summary": report_data['summary'],
        "history": history_serializer.data
    }, status=status.HTTP_200_OK)


@extend_schema(
    summary="Отримати статистику філії",
    parameters=[
        OpenApiParameter(
            name='branch_id',
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            required=True,
            description="ID філії"
        ),
        OpenApiParameter(
            name='start_date',
            type=OpenApiTypes.DATE,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Початкова дата (YYYY-MM-DD)"
        ),
        OpenApiParameter(
            name='end_date',
            type=OpenApiTypes.DATE,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Кінцева дата (YYYY-MM-DD)"
        ),
    ],
    responses={200: OpenApiTypes.OBJECT}
)
@api_view(['GET'])
@permission_classes([IsAdmin])
def branch_statistics_report_view(request):
    branch_id = request.query_params.get('branch_id')
    if not branch_id:
        raise ValidationError({"branch_id": "branch_id query parameter is required."})

    start_date = request.query_params.get('start_date')
    end_date = request.query_params.get('end_date')

    stats = get_branch_statistics_data(branch_id, start_date, end_date)
    return Response(stats, status=status.HTTP_200_OK)