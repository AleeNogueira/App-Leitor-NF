

from django.urls import path
from app import views as app_views
from app import views_cadastros
from app import views_consulta

urlpatterns = [
    path("login/", app_views.login_view, name="login"),
    path("logout/", app_views.logout_view, name="logout"),
    path("", app_views.upload_nota_fiscal, name="upload_nota_fiscal"),
    path("login/upload/", app_views.upload_nota_fiscal, name="upload_nota_fiscal_alias"),
    path("confirmar/", app_views.confirmar_nota_fiscal, name="confirmar_nota_fiscal"),
    path("consulta/", views_consulta.consulta_rag, name="consulta_rag"),
    path("cadastros/<slug:slug>/", views_cadastros.cadastro_lista, name="cadastro_lista"),
    path("cadastros/<slug:slug>/novo/", views_cadastros.cadastro_form, name="cadastro_novo"),
    path("cadastros/<slug:slug>/<int:pk>/editar/", views_cadastros.cadastro_form, name="cadastro_editar"),
    path("cadastros/<slug:slug>/<int:pk>/excluir/", views_cadastros.cadastro_inativar, name="cadastro_inativar"),
    path("cadastros/<slug:slug>/<int:pk>/reativar/", views_cadastros.cadastro_reativar, name="cadastro_reativar"),
]