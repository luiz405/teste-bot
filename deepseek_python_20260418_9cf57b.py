import os
import re
import sqlite3
from datetime import datetime
from dotenv import load_dotenv
import bcrypt
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

# Carrega variáveis do arquivo .env (opcional)
load_dotenv()

# Configurações
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")  # Defina sua variável de ambiente ou coloque o token aqui
if not TOKEN:
    raise ValueError("8601279961:AAGhDPAWvJEszb-oRKwo7_L3ZQatM2TQzqw")

# Estados das conversas
EMAIL, SENHA, TELEFONE, NOME = range(4)
LOGIN_EMAIL, LOGIN_SENHA = range(4, 6)

# Banco de dados SQLite
DB_NAME = "caloteiros.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            phone TEXT NOT NULL,
            name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS golpistas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            phone TEXT NOT NULL,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    """)
    # Índice para busca rápida por telefone
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_golpistas_phone ON golpistas(phone)")
    conn.commit()
    conn.close()

# Funções auxiliares do banco
def criar_usuario(email, senha_plana, telefone, nome):
    hashed = bcrypt.hashpw(senha_plana.encode('utf-8'), bcrypt.gensalt())
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO users (email, password_hash, phone, name) VALUES (?, ?, ?, ?)",
            (email, hashed, telefone, nome)
        )
        conn.commit()
        user_id = cursor.lastrowid
        conn.close()
        return user_id
    except sqlite3.IntegrityError:
        conn.close()
        return None  # email já existe

def autenticar_usuario(email, senha_plana):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT id, password_hash FROM users WHERE email = ?", (email,))
    row = cursor.fetchone()
    conn.close()
    if row and bcrypt.checkpw(senha_plana.encode('utf-8'), row[1]):
        return row[0]  # user_id
    return None

def cadastrar_golpista(user_id, telefone, descricao=""):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO golpistas (user_id, phone, description) VALUES (?, ?, ?)",
        (user_id, telefone, descricao)
    )
    conn.commit()
    conn.close()

def consultar_golpista(telefone):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT u.name, g.phone, g.description, g.created_at
        FROM golpistas g
        JOIN users u ON g.user_id = u.id
        WHERE g.phone = ?
        ORDER BY g.created_at DESC
    """, (telefone,))
    resultados = cursor.fetchall()
    conn.close()
    return resultados

def listar_golpistas_do_usuario(user_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT phone, description, created_at FROM golpistas WHERE user_id = ? ORDER BY created_at DESC",
        (user_id,)
    )
    rows = cursor.fetchall()
    conn.close()
    return rows

# Handlers
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if context.user_data.get("logged_in"):
        await update.message.reply_text(
            "✅ Você já está logado.\n"
            "Comandos disponíveis:\n"
            "/cadastrar_golpista <telefone> [descrição]\n"
            "/consultar <telefone>\n"
            "/meus_golpistas\n"
            "/logout"
        )
    else:
        keyboard = [
            [InlineKeyboardButton("🔐 Login", callback_data="login")],
            [InlineKeyboardButton("📝 Cadastrar", callback_data="cadastrar")],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            "👋 Bem-vindo ao Bot Anti-Caloteiro!\n"
            "Você pode consultar e cadastrar golpistas por número de telefone.\n"
            "Escolha uma opção:",
            reply_markup=reply_markup,
        )

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "login":
        await query.edit_message_text("Por favor, envie seu e-mail para login.")
        return LOGIN_EMAIL
    elif query.data == "cadastrar":
        await query.edit_message_text("Vamos criar seu cadastro.\nEnvie seu e-mail:")
        return EMAIL
    return ConversationHandler.END

# --- Fluxo de Cadastro ---
async def cadastro_email(update: Update, context: ContextTypes.DEFAULT_TYPE):
    email = update.message.text.strip()
    if not re.match(r"[^@]+@[^@]+\.[^@]+", email):
        await update.message.reply_text("❌ E-mail inválido. Tente novamente:")
        return EMAIL
    context.user_data["cadastro_email"] = email
    await update.message.reply_text("E-mail aceito! Agora envie sua senha:")
    return SENHA

async def cadastro_senha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    senha = update.message.text
    if len(senha) < 6:
        await update.message.reply_text("❌ A senha deve ter pelo menos 6 caracteres. Tente novamente:")
        return SENHA
    context.user_data["cadastro_senha"] = senha
    await update.message.reply_text("Senha aceita! Agora envie seu número de telefone (com DDD, apenas números):")
    return TELEFONE

async def cadastro_telefone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telefone = re.sub(r"\D", "", update.message.text)  # apenas dígitos
    if len(telefone) < 10 or len(telefone) > 11:
        await update.message.reply_text("❌ Número inválido. Use DDD + número (ex: 11999999999). Tente novamente:")
        return TELEFONE
    context.user_data["cadastro_telefone"] = telefone
    await update.message.reply_text("Por último, envie seu nome (como deseja ser chamado):")
    return NOME

async def cadastro_nome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    nome = update.message.text.strip()
    if not nome:
        await update.message.reply_text("❌ Nome não pode estar vazio. Envie seu nome:")
        return NOME
    email = context.user_data["cadastro_email"]
    senha = context.user_data["cadastro_senha"]
    telefone = context.user_data["cadastro_telefone"]
    user_id = criar_usuario(email, senha, telefone, nome)
    if user_id:
        await update.message.reply_text("✅ Cadastro realizado com sucesso! Agora faça login usando /login")
    else:
        await update.message.reply_text("❌ Este e-mail já está cadastrado. Tente outro ou faça login.")
    # Limpa dados temporários
    for key in ["cadastro_email", "cadastro_senha", "cadastro_telefone"]:
        context.user_data.pop(key, None)
    return ConversationHandler.END

async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Operação cancelada.")
    return ConversationHandler.END

# --- Fluxo de Login ---
async def login_email(update: Update, context: ContextTypes.DEFAULT_TYPE):
    email = update.message.text.strip()
    context.user_data["login_email"] = email
    await update.message.reply_text("Agora envie sua senha:")
    return LOGIN_SENHA

async def login_senha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    senha = update.message.text
    email = context.user_data.get("login_email")
    user_id = autenticar_usuario(email, senha)
    if user_id:
        context.user_data["logged_in"] = True
        context.user_data["user_id"] = user_id
        context.user_data["user_email"] = email
        await update.message.reply_text("✅ Login efetuado com sucesso!\nUse /cadastrar_golpista <telefone> [descrição] ou /consultar <telefone>")
    else:
        await update.message.reply_text("❌ E-mail ou senha inválidos. Tente novamente com /login")
    context.user_data.pop("login_email", None)
    return ConversationHandler.END

# --- Comandos pós-login ---
async def cadastrar_golpista(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("logged_in"):
        await update.message.reply_text("🔒 Você precisa fazer login primeiro. Use /login")
        return
    args = context.args
    if not args:
        await update.message.reply_text("Uso: /cadastrar_golpista <telefone> [descrição opcional]\nExemplo: /cadastrar_golpista 11999999999 'Fez um pix e sumiu'")
        return
    telefone = re.sub(r"\D", "", args[0])
    if len(telefone) < 10 or len(telefone) > 11:
        await update.message.reply_text("❌ Número de telefone inválido. Use apenas dígitos com DDD.")
        return
    descricao = " ".join(args[1:]) if len(args) > 1 else ""
    user_id = context.user_data["user_id"]
    cadastrar_golpista(user_id, telefone, descricao)
    await update.message.reply_text(f"⚠️ Golpista com telefone {telefone} foi cadastrado com sucesso!")

async def consultar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("logged_in"):
        await update.message.reply_text("🔒 Você precisa fazer login primeiro. Use /login")
        return
    args = context.args
    if not args:
        await update.message.reply_text("Uso: /consultar <telefone>\nExemplo: /consultar 11999999999")
        return
    telefone = re.sub(r"\D", "", args[0])
    resultados = consultar_golpista(telefone)
    if not resultados:
        await update.message.reply_text(f"✅ O número {telefone} não consta na nossa lista de golpistas.")
    else:
        resposta = f"⚠️ **ALERTA:** O número {telefone} foi reportado como golpista por {len(resultados)} pessoa(s):\n\n"
        for nome, tel, desc, data in resultados:
            data_str = datetime.strptime(data, "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y %H:%M")
            desc_texto = f" - Descrição: {desc}" if desc else ""
            resposta += f"📌 Reportado por: {nome}\n   Telefone: {tel}\n   Data: {data_str}{desc_texto}\n\n"
        await update.message.reply_text(resposta, parse_mode="Markdown")

async def meus_golpistas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("logged_in"):
        await update.message.reply_text("🔒 Faça login primeiro.")
        return
    user_id = context.user_data["user_id"]
    lista = listar_golpistas_do_usuario(user_id)
    if not lista:
        await update.message.reply_text("Você ainda não cadastrou nenhum golpista.")
        return
    texto = "📋 **Seus golpistas cadastrados:**\n\n"
    for phone, desc, data in lista:
        data_str = datetime.strptime(data, "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y")
        desc_texto = f" - {desc}" if desc else ""
        texto += f"• {phone} (cadastrado em {data_str}){desc_texto}\n"
    await update.message.reply_text(texto, parse_mode="Markdown")

async def logout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("logged_in"):
        context.user_data.clear()
        await update.message.reply_text("🔓 Você saiu da sua conta. Use /start para voltar.")
    else:
        await update.message.reply_text("Você não está logado.")

# Handlers de erro e cancelamento
async def unknown(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Comando não reconhecido. Use /start para ver as opções.")

def main():
    init_db()
    app = Application.builder().token(TOKEN).build()

    # ConversationHandler para cadastro
    cadastro_conv = ConversationHandler(
        entry_points=[CommandHandler("cadastrar", lambda u,c: u.message.reply_text("Use /start para iniciar o cadastro."))],
        states={
            EMAIL: [MessageHandler(filters.TEXT & ~filters.COMMAND, cadastro_email)],
            SENHA: [MessageHandler(filters.TEXT & ~filters.COMMAND, cadastro_senha)],
            TELEFONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, cadastro_telefone)],
            NOME: [MessageHandler(filters.TEXT & ~filters.COMMAND, cadastro_nome)],
        },
        fallbacks=[CommandHandler("cancelar", cancelar)],
    )

    # ConversationHandler para login (iniciado via callback)
    login_conv = ConversationHandler(
        entry_points=[],  # será iniciado pelo callback do botão
        states={
            LOGIN_EMAIL: [MessageHandler(filters.TEXT & ~filters.COMMAND, login_email)],
            LOGIN_SENHA: [MessageHandler(filters.TEXT & ~filters.COMMAND, login_senha)],
        },
        fallbacks=[CommandHandler("cancelar", cancelar)],
    )

    # Adiciona handlers
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("logout", logout))
    app.add_handler(CommandHandler("cadastrar_golpista", cadastrar_golpista))
    app.add_handler(CommandHandler("consultar", consultar))
    app.add_handler(CommandHandler("meus_golpistas", meus_golpistas))
    app.add_handler(cadastro_conv)
    app.add_handler(login_conv)

    # Callback para botões inline (start)
    app.add_handler(CallbackQueryHandler(button_callback, pattern="^(login|cadastrar)$"))

    # Handler para comandos desconhecidos
    app.add_handler(MessageHandler(filters.COMMAND, unknown))

    print("Bot iniciado...")
    app.run_polling()

if __name__ == "__main__":
    main()