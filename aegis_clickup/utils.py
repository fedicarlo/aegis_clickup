from datetime import datetime


def formatar_data(timestamp_ms):
    if not timestamp_ms:
        return "sem prazo"
    dt = datetime.fromtimestamp(int(timestamp_ms) / 1000)
    return dt.strftime("%d/%m/%Y")


def obter_seller(tarefa):
    return (
        tarefa.get("folder", {}).get("name")
        or tarefa.get("list", {}).get("name")
        or "Sem seller"
    )
