import json
import os
from openai import OpenAI, AuthenticationError, APIConnectionError
from dotenv import load_dotenv
from utils import formatar_data, obter_seller

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not OPENAI_API_KEY:
    raise RuntimeError(
        "Variável de ambiente OPENAI_API_KEY não encontrada. "
        "Defina-a no arquivo .env antes de executar o projeto."
    )

client = OpenAI(api_key=OPENAI_API_KEY)


def analisar_tarefas(tarefas):
    itens = tarefas.get("tasks", [])

    if not itens:
        return "Nenhuma tarefa atribuída foi encontrada no ClickUp."

    lista = []

    for i, t in enumerate(itens, start=1):
        status = t.get("status", {}).get("status", "sem status")
        prioridade = (t.get("priority") or {}).get("priority", "não definida")
        prazo = formatar_data(t.get("due_date"))
        origem = t.get("_origem", "desconhecida")
        seller = obter_seller(t)
        lista.append(
            f"{i}. nome: {t.get('name', 'sem nome')} | "
            f"seller: {seller} | status: {status} | prioridade: {prioridade} | prazo: {prazo} | origem: {origem}"
        )

    tarefas_formatadas = "\n".join(lista)

    prompt = f"""
Você é um gestor de operações.

Analise exclusivamente a lista de tarefas abaixo. A lista NÃO está vazia e contém {len(itens)} tarefas reais do ClickUp.

Sua resposta deve:
1. Criar uma seção "Resumo por seller", separando os sellers.
2. Em cada seller, destacar tarefas prioritárias, próximas ações e possíveis bloqueios.
3. Identificar diferenças entre tarefas de origem "atribuida" e "mencao" quando isso mudar a urgência.
4. Citar os nomes exatos das tarefas.
5. Não dizer que a lista está vazia.

TAREFAS:
{tarefas_formatadas}
    """

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}]
        )
    except AuthenticationError as exc:
        raise RuntimeError(
            "A autenticação com a OpenAI falhou. "
            "Verifique a variável OPENAI_API_KEY no arquivo .env: a chave atual foi rejeitada pela API."
        ) from exc
    except APIConnectionError as exc:
        raise RuntimeError(
            "Não foi possível conectar à OpenAI. "
            "Verifique sua conexão de rede e tente novamente."
        ) from exc

    return response.choices[0].message.content


# ── Chat agent com tool use ────────────────────────────────────────────────────

_CHAT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "atualizar_status_tarefa",
            "description": "Atualiza o status de uma tarefa no ClickUp pelo ID",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "ID da tarefa"},
                    "novo_status": {
                        "type": "string",
                        "description": (
                            "Novo status. Valores válidos: 'to do', 'open', "
                            "'em processo', 'in progress', 'acompanhamento', "
                            "'concluída', 'closed'"
                        )
                    }
                },
                "required": ["task_id", "novo_status"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "comentar_tarefa",
            "description": "Adiciona um comentário em uma tarefa do ClickUp pelo ID",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "ID da tarefa"},
                    "texto": {"type": "string", "description": "Texto do comentário"}
                },
                "required": ["task_id", "texto"]
            }
        }
    }
]


def _executar_tool(nome, args, acoes):
    from clickup_client import atualizar_status, adicionar_comentario

    if nome == "atualizar_status_tarefa":
        task_id = args["task_id"]
        novo_status = args["novo_status"]
        try:
            atualizar_status(task_id, novo_status)
            acoes.append({"tipo": "status_atualizado", "task_id": task_id, "novo_status": novo_status})
            return f"Status atualizado para '{novo_status}' com sucesso."
        except Exception as exc:
            return f"Erro ao atualizar status: {exc}"

    if nome == "comentar_tarefa":
        task_id = args["task_id"]
        texto = args["texto"]
        try:
            adicionar_comentario(task_id, texto)
            acoes.append({"tipo": "comentario_adicionado", "task_id": task_id})
            return "Comentário adicionado com sucesso."
        except Exception as exc:
            return f"Erro ao adicionar comentário: {exc}"

    return "Ferramenta desconhecida."


def chat_agent(mensagem, historico, tarefas):
    tarefas_ctx = ""
    if tarefas:
        linhas = []
        for t in tarefas:
            alerta = f" [{t['prazo_alerta']['texto']}]" if t.get("prazo_alerta") else ""
            linhas.append(
                f"ID:{t['id']} | {t['nome']} | seller: {t['seller']} | "
                f"status: {t['status']} | prioridade: {t['prioridade']} | "
                f"prazo: {t['prazo']}{alerta} | origem: {t['origem']}"
            )
        tarefas_ctx = "\n".join(linhas)

    system = (
        "Você é AEGIS, assistente de gestão de operações integrado ao ClickUp.\n"
        "Responda sempre em português, de forma direta e objetiva.\n\n"
        f"Tarefas abertas no momento:\n"
        f"{tarefas_ctx if tarefas_ctx else 'Nenhuma tarefa carregada ainda.'}\n\n"
        "Ao identificar uma tarefa pelo nome mencionado pelo usuário, use o ID correto para executar ações.\n"
        "Após executar qualquer ação, confirme o que foi feito de forma clara."
    )

    messages = [{"role": "system", "content": system}]
    for h in historico:
        messages.append({"role": h["role"], "content": h["content"]})
    messages.append({"role": "user", "content": mensagem})

    acoes = []

    try:
        for _ in range(5):
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=messages,
                tools=_CHAT_TOOLS,
                tool_choice="auto"
            )

            msg = response.choices[0].message

            if not msg.tool_calls:
                return {"resposta": msg.content or "", "acoes": acoes}

            messages.append({
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments
                        }
                    }
                    for tc in msg.tool_calls
                ]
            })

            for tc in msg.tool_calls:
                resultado = _executar_tool(
                    tc.function.name,
                    json.loads(tc.function.arguments),
                    acoes
                )
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": resultado
                })

        return {"resposta": "Não consegui concluir a operação.", "acoes": acoes}

    except AuthenticationError as exc:
        raise RuntimeError("Autenticação OpenAI falhou. Verifique OPENAI_API_KEY.") from exc
    except APIConnectionError as exc:
        raise RuntimeError("Sem conexão com a OpenAI. Verifique sua rede.") from exc
