"""
URL configuration for backend project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse
from rest_framework.routers import DefaultRouter
from api_docs import api_documentation, course_creation_contract, contact_contract, landing_page_contract, teacher_project_contract, teacher_assignment_contract, class_events_contract, teacher_student_record_contract, student_lesson_detail_contract, student_assignment_submission_contract, teacher_sms_messaging_contract
from student import views as student_views
from communication.staff_messages_views import StaffMessagesInboxPageView
from teacher.calendar_views import StaffCalendarWeekPageView
from teacher.roster_views import StaffTeacherRosterPageView
from billings.ledger_views import StaffPaymentLedgerPageView
from ai_service.generation_views import LessonQuestionGenerationTaskView
from ai_service.teacher_grading_views import TeacherGradingTaskView
from tutorx.grading_views import TutorXGradeSubmissionTaskView

# Create API router
router = DefaultRouter()

urlpatterns = [
    path("admin/", admin.site.urls),
    path("staff/calendar/", StaffCalendarWeekPageView.as_view(), name="staff-calendar-week"),
    path("staff/teachers/", StaffTeacherRosterPageView.as_view(), name="staff-teacher-roster"),
    path("staff/messages/", StaffMessagesInboxPageView.as_view(), name="staff-messages-inbox"),
    path("staff/billing/payments/", StaffPaymentLedgerPageView.as_view(), name="staff-payment-ledger"),

    # API endpoints
    path("api/auth/", include('authentication.urls')),
    path("api/courses/", include('courses.urls')),
    path("api/billing/", include('billings.urls')),
    path("api/student/", include('student.urls')),
    path("api/teacher/", include('teacher.urls')),
    path("api/ai/", include('ai.urls')),
    path("api/settings/", include('settings.urls')),
    path("api/home/", include('home.urls')),
    path("api/portfolio/", include('portfolio.urls')),
    path("api/tutorx/", include('tutorx.urls')),
    path("api/teacher-assistant/", include("teacher_assistant.urls")),
    path(
        "api/internal/tutorx/grade-submission/",
        TutorXGradeSubmissionTaskView.as_view(),
        name="tutorx-grade-submission-task",
    ),
    path(
        "api/internal/ai/generate-lesson-questions/",
        LessonQuestionGenerationTaskView.as_view(),
        name="ai-generate-lesson-questions-task",
    ),
    path(
        "api/internal/ai/grade-teacher-submission/",
        TeacherGradingTaskView.as_view(),
        name="ai-grade-teacher-submission-task",
    ),
    path("api/studycoach/", include('studycoach.urls')),
    path("api/blog/", include('blog.urls')),
    path("api/lead-magnet/", include('lead_magnet.urls')),
    path("api/communication/", include("communication.urls")),
    path("api/communication/staff/messages/", include("communication.staff_urls")),
    path("api/communication/staff/whatsapp/", include("communication.staff_whatsapp_urls")),
    path("api/webhooks/", include("communication.webhook_urls")),
    path("api/bridge/", include("communication.bridge_urls")),
    path(
        "api/public/flask-app/<str:public_handle>/<str:flask_slug>/",
        student_views.PublicFlaskAppView.as_view(),
        name="public_flask_app",
    ),
    path("api/", include(router.urls)),
    
    # Public marketing program landing pages (simplified URL)
    path("programs/", include('marketing.urls')),
    
    # API Documentation
    path("api/docs/", api_documentation, name="api_documentation"),
    path("api/docs/course-creation/", course_creation_contract, name="course_creation_contract"),
    path("api/docs/contact/", contact_contract, name="contact_contract"),
    path("api/docs/landing-page/", landing_page_contract, name="landing_page_contract"),
    path("api/docs/teacher-projects/", teacher_project_contract, name="teacher_project_contract"),
    path("api/docs/teacher-assignments/", teacher_assignment_contract, name="teacher_assignment_contract"),
    path("api/docs/class-events/", class_events_contract, name="class_events_contract"),
    path("api/docs/teacher-student-record/", teacher_student_record_contract, name="teacher_student_record_contract"),
    path("api/docs/student-lesson-detail/", student_lesson_detail_contract, name="student_lesson_detail_contract"),
    path("api/docs/student-assignment-submission/", student_assignment_submission_contract, name="student_assignment_submission_contract"),
    path("api/docs/teacher-sms-messaging/", teacher_sms_messaging_contract, name="teacher_sms_messaging_contract"),
    
    # Health check endpoint
    path("health/", lambda request: JsonResponse({"status": "ok"})),
    
    # Root endpoint for testing
    path("", lambda request: JsonResponse({
        "message": "Little Learners Tech API", 
        "status": "running",
        "debug": {
            "database_engine": request.META.get('DJANGO_SETTINGS_MODULE', 'unknown'),
            "environment": request.META.get('ENVIRONMENT', 'unknown')
        }
    })),
    
    # Debug endpoint to test admin access
    path("debug/", lambda request: JsonResponse({
        "message": "Debug endpoint",
        "admin_url": "/admin/",
        "database_engine": request.META.get('DJANGO_SETTINGS_MODULE', 'unknown'),
        "user_authenticated": request.user.is_authenticated if hasattr(request, 'user') else False,
        "static_url": "/static/",
        "media_url": "/media/"
    })),
]

# Import JsonResponse for health check
from django.http import JsonResponse
