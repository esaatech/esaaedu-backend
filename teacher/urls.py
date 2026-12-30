from django.urls import path
from communication.views import (
    TeacherMessageTemplateListView,
    TeacherSmsInboundMarkReadView,
    TeacherSmsInboundUnreadCountView,
    TeacherSmsSendView,
    TeacherWhatsappSendView,
    TeacherWhatsappTemplateListView,
    TeacherWhatsappWindowView,
    TeacherSmsUnreadCountView,
    TeacherWhatsappUnreadCountView,
    TeacherStudentOutboundThreadMarkReadView,
    TeacherStudentOutboundThreadView,
)
from . import generation_job_views
from . import views
from . import views_lesson_video_upload
from .calendar_views import StaffCalendarWeekApiView, StaffClassDialogApiView, StaffTeacherDialogApiView
from .roster_views import StaffTeacherRosterDetailView, StaffTeacherRosterListView
from student import views as student_views

app_name = 'teacher'

urlpatterns = [
    path('staff/teachers/', StaffTeacherRosterListView.as_view(), name='staff_teacher_roster_list'),
    path(
        'staff/teachers/<int:teacher_id>/',
        StaffTeacherRosterDetailView.as_view(),
        name='staff_teacher_roster_detail',
    ),
    path('staff/calendar/week/', StaffCalendarWeekApiView.as_view(), name='staff_calendar_week'),
    path('staff/classes/<uuid:class_id>/dialog/', StaffClassDialogApiView.as_view(), name='staff_class_dialog'),
    path(
        'staff/teachers/<int:teacher_id>/dialog/',
        StaffTeacherDialogApiView.as_view(),
        name='staff_teacher_dialog',
    ),
    path('profile/', views.TeacherProfileAPIView.as_view(), name='teacher_profile'),
    path('schedule/', views.TeacherScheduleAPIView.as_view(), name='teacher_schedule'),
    path('timetable/', views.TeacherTimetableAPIView.as_view(), name='teacher_timetable'),
    path('classroom/classes/', views.TeacherClassroomClassesView.as_view(), name='teacher_classroom_classes'),
    
    # Project Management URLs
    path('projects/', views.ProjectManagementView.as_view(), name='project_management'),
    path('projects/<int:project_id>/', views.ProjectManagementView.as_view(), name='project_detail'),
    path('projects/<int:project_id>/grading/', views.ProjectGradingView.as_view(), name='project_grading'),
    path('projects/submissions/<int:submission_id>/', views.ProjectSubmissionDetailView.as_view(), name='submission_detail'),
    path('projects/dashboard/', views.ProjectDashboardView.as_view(), name='project_dashboard'),
    
    # Assignment Management URLs
    path('assignments/', views.AssignmentManagementView.as_view(), name='assignment_management'),
    path('assignments/<uuid:assignment_id>/', views.AssignmentManagementView.as_view(), name='assignment_detail'),
    path('assignments/<uuid:assignment_id>/questions/', views.AssignmentQuestionManagementView.as_view(), name='assignment_questions'),
    path('assignments/<uuid:assignment_id>/questions/reorder/', views.AssignmentQuestionReorderView.as_view(), name='assignment_question_reorder'),
    path('assignments/<uuid:assignment_id>/questions/<uuid:question_id>/', views.AssignmentQuestionManagementView.as_view(), name='assignment_question_detail'),
    path('assignments/<uuid:assignment_id>/grading/', views.AssignmentGradingView.as_view(), name='assignment_grading'),
    path('assignments/<uuid:assignment_id>/grading/<uuid:submission_id>/return/', views.AssignmentReturnSubmissionView.as_view(), name='assignment_submission_return'),
    path('assignments/<uuid:assignment_id>/grading/<uuid:submission_id>/', views.AssignmentGradingView.as_view(), name='assignment_submission_grading'),
    path('assignments/<uuid:assignment_id>/grading/<uuid:submission_id>/ai-grade/', views.AssignmentAIGradingView.as_view(), name='assignment_ai_grading'),
    
    # Course Assessment (Test/Exam) Grading URLs
    path('assessments/<uuid:assessment_id>/grading/', views.CourseAssessmentGradingView.as_view(), name='assessment_grading'),
    path('assessments/<uuid:assessment_id>/grading/<uuid:submission_id>/ai-grade/', views.CourseAssessmentAIGradingView.as_view(), name='assessment_ai_grading'),
    path('assessments/<uuid:assessment_id>/grading/<uuid:submission_id>/return/', views.CourseAssessmentReturnSubmissionView.as_view(), name='assessment_submission_return'),
    path('assessments/<uuid:assessment_id>/grading/<uuid:submission_id>/', views.CourseAssessmentGradingView.as_view(), name='assessment_submission_grading'),
    
    # Student Assessment Submissions (Get all tests/exams for a student in one call)
    path('students/<int:student_id>/assessments/', views.StudentAssessmentSubmissionsView.as_view(), name='student_assessment_submissions'),
    # Student Project Submissions (Get all projects for a student in one call)
    path('students/<int:student_id>/projects/', views.StudentProjectSubmissionsView.as_view(), name='student_project_submissions'),
    path(
        'students/<int:student_id>/messaging-context/',
        views.TeacherStudentMessagingContextView.as_view(),
        name='teacher_student_messaging_context',
    ),
    path(
        'students/<int:student_id>/outbound-thread/mark-read/',
        TeacherStudentOutboundThreadMarkReadView.as_view(),
        name='teacher_student_outbound_thread_mark_read',
    ),
    path(
        'students/<int:student_id>/outbound-thread/',
        TeacherStudentOutboundThreadView.as_view(),
        name='teacher_student_outbound_thread',
    ),
    
    # Code Snippet URLs (for teacher Tools page)
    path('code-snippets/', student_views.TeacherCodeSnippetListView.as_view(), name='teacher_code_snippet_list'),
    path('code-snippets/create/', student_views.CodeSnippetCreateView.as_view(), name='teacher_code_snippet_create'),
    path('code-snippets/<uuid:code_id>/', student_views.CodeSnippetDetailView.as_view(), name='teacher_code_snippet_detail'),
    path('code-snippets/share/<str:share_token>/', student_views.CodeSnippetShareView.as_view(), name='teacher_code_snippet_share'),
    
    # AI Generation URLs
    path('courses/<uuid:course_id>/ai/generate-introduction/', views.AIGenerateCourseIntroductionView.as_view(), name='ai_generate_course_introduction'),
    path('courses/<uuid:course_id>/ai/generate-course-detail/', views.AIGenerateCourseDetailView.as_view(), name='ai_generate_course_detail'),
    path('courses/<uuid:course_id>/ai/generate-lessons/', views.AIGenerateCourseLessonsView.as_view(), name='ai_generate_course_lessons'),
    path(
        'courses/<uuid:course_id>/ai/prompts/<str:kind>/',
        views.CourseTeacherPromptView.as_view(),
        name='course_teacher_prompt',
    ),
    path('lessons/<uuid:lesson_id>/ai/generate-quiz/', views.AIGenerateQuizView.as_view(), name='ai_generate_quiz'),
    path('lessons/<uuid:lesson_id>/ai/generate-assignment/', views.AIGenerateAssignmentView.as_view(), name='ai_generate_assignment'),
    path(
        'lessons/<uuid:lesson_id>/ai/generation-job/',
        generation_job_views.LessonGenerationJobView.as_view(),
        name='lesson_generation_job',
    ),
    
    # Video Material URLs
    path('video-materials/', views.VideoMaterialView.as_view(), name='video_material_create'),
    path('video-materials/<uuid:video_material_id>/', views.VideoMaterialView.as_view(), name='video_material_detail'),
    path('video-materials/<uuid:video_material_id>/transcribe/', views.VideoMaterialTranscribeView.as_view(), name='video_material_transcribe'),
    
    # Document Upload URLs
    path('documents/upload/', views.DocumentUploadView.as_view(), name='document_upload'),
    
    # Audio/Video Upload URLs
    path('audio-video/upload/', views.AudioVideoUploadView.as_view(), name='audio_video_upload'),
    path('audio-video/delete/', views.AudioVideoDeleteView.as_view(), name='audio_video_delete'),

    # Staged lesson video uploads (signed URL → GCS → convert)
    path(
        'lesson-video-uploads/',
        views_lesson_video_upload.LessonVideoUploadCreateView.as_view(),
        name='lesson_video_upload_create',
    ),
    path(
        'lesson-video-uploads/<uuid:upload_id>/',
        views_lesson_video_upload.LessonVideoUploadDetailView.as_view(),
        name='lesson_video_upload_detail',
    ),
    path(
        'lesson-video-uploads/<uuid:upload_id>/complete/',
        views_lesson_video_upload.LessonVideoUploadCompleteView.as_view(),
        name='lesson_video_upload_complete',
    ),
    path(
        'lesson-video-uploads/<uuid:upload_id>/convert/',
        views_lesson_video_upload.LessonVideoUploadConvertView.as_view(),
        name='lesson_video_upload_convert',
    ),
    path(
        'lessons/<uuid:lesson_id>/video-upload/',
        views_lesson_video_upload.LessonVideoUploadForLessonView.as_view(),
        name='lesson_video_upload_for_lesson',
    ),
    
    # Course Image Upload URLs
    path('course-images/upload/', views.CourseImageUploadView.as_view(), name='course_image_upload'),
    
    # All File Upload URLs (generic endpoint for all file types)
    path('files/upload/', views.AllFileUploadView.as_view(), name='all_file_upload'),
    
    # Messaging URLs (templates + SMS; conversations below)
    path('message-templates/', TeacherMessageTemplateListView.as_view(), name='teacher_message_templates'),
    path('sms/send/', TeacherSmsSendView.as_view(), name='teacher_sms_send'),
    path('whatsapp/send/', TeacherWhatsappSendView.as_view(), name='teacher_whatsapp_send'),
    path(
        'whatsapp/templates/',
        TeacherWhatsappTemplateListView.as_view(),
        name='teacher_whatsapp_templates',
    ),
    path(
        'whatsapp/window/',
        TeacherWhatsappWindowView.as_view(),
        name='teacher_whatsapp_window',
    ),
    path(
        'sms/unread-count/',
        TeacherSmsUnreadCountView.as_view(),
        name='teacher_sms_unread_count',
    ),
    path(
        'whatsapp/unread-count/',
        TeacherWhatsappUnreadCountView.as_view(),
        name='teacher_whatsapp_unread_count',
    ),
    path(
        'sms/inbound/unread-count/',
        TeacherSmsInboundUnreadCountView.as_view(),
        name='teacher_sms_inbound_unread_count',
    ),
    path(
        'sms/inbound/<uuid:log_id>/read/',
        TeacherSmsInboundMarkReadView.as_view(),
        name='teacher_sms_inbound_mark_read',
    ),
    path('students/<int:student_id>/conversations/', views.StudentConversationsListView.as_view(), name='student_conversations'),
    path('conversations/<uuid:conversation_id>/messages/', views.ConversationMessagesView.as_view(), name='conversation_messages'),
    path('messages/<uuid:message_id>/read/', views.MarkMessageReadView.as_view(), name='mark_message_read'),
    path('conversations/unread-count/', views.UnreadCountView.as_view(), name='unread_count'),
    path('students/<int:student_id>/unread-count/', views.StudentUnreadCountView.as_view(), name='student_unread_count'),
]
