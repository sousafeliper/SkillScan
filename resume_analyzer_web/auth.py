from functools import wraps
import logging
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from .config import supabase_client

# Cria o Blueprint: um conjunto de rotas de autenticação
auth_bp = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)


def login_required(f):
    """
    Decorator para garantir que o usuário está logado antes de acessar uma rota.
    """

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            flash("Você precisa estar logado para acessar esta página.", "warning")
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)

    return decorated_function


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """
    Lida com o processo de login do usuário.
    """
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        try:
            auth_response = supabase_client.auth.sign_in_with_password({
                "email": email,
                "password": password
            })
            session['user'] = {'id': auth_response.user.id, 'email': auth_response.user.email}
            logger.info(f"Usuário {email} logado com sucesso.")
            # Redireciona para a página principal da ferramenta após o login
            return redirect(url_for('primeira_analise'))
        except Exception as e:
            logger.error(f"Falha na tentativa de login para {email}: {e}")
            flash("Email ou senha inválidos. Por favor, tente novamente.", "error")
            return redirect(url_for('auth.login'))

    return render_template('login.html')


# ===================================================================
# --- FUNÇÃO DE CADASTRO ---
# ===================================================================
@auth_bp.route('/cadastro', methods=['GET', 'POST'])
def cadastro():
    """
    Lida com o GET (mostrar formulário de cadastro) e POST (processar novo cadastro).
    """
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        # 1. Validação dos dados recebidos
        if not email or not password or not confirm_password:
            flash("Todos os campos são obrigatórios.", "error")
            return redirect(url_for('auth.cadastro'))

        if password != confirm_password:
            flash("As senhas não coincidem. Por favor, tente novamente.", "error")
            return redirect(url_for('auth.cadastro'))

        # O Supabase exige no mínimo 6 caracteres para a senha
        if len(password) < 6:
            flash("A senha deve ter no mínimo 6 caracteres.", "error")
            return redirect(url_for('auth.cadastro'))

        # 2. Tenta criar o usuário no Supabase
        try:
            # O Supabase já lida com a verificação de email duplicado
            auth_response = supabase_client.auth.sign_up({
                "email": email,
                "password": password,
            })
            logger.info(f"Nova conta criada para {email}. Aguardando confirmação.")
            # O Supabase envia um e-mail de confirmação por padrão.
            flash("Conta criada com sucesso! Verifique seu e-mail para ativá-la antes de fazer o login.", "success")
            # Redireciona para a página de login após o sucesso
            return redirect(url_for('auth.login'))
        except Exception as e:
            error_message = str(e)
            logger.error(f"Falha ao tentar cadastrar {email}: {error_message}")
            if "User already registered" in error_message:
                flash("Este endereço de e-mail já está cadastrado.", "error")
            else:
                flash("Ocorreu um erro ao criar sua conta. Tente novamente.", "error")
            return redirect(url_for('auth.cadastro'))

    # Se for um GET, apenas mostra a página de cadastro
    return render_template('cadastro.html')


@auth_bp.route('/logout')
@login_required
def logout():
    """
    Remove o usuário da sessão e o redireciona para a página de login.
    """
    session.pop('user', None)
    flash("Você foi desconectado.", "info")
    return redirect(url_for('auth.login'))