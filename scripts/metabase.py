"""Apply MDC reporting metadata to a Metabase instance."""

import argparse
import json
import os
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


MEMBER_FIELDS = {
    "id": "ID",
    "name": "Nome",
    "is_church_member": "Membro da igreja",
    "photo": "Foto",
    "registration_type": "Tipo de cadastro",
    "classifications": "Classificações ministeriais",
    "cpf": "CPF",
    "birth_date": "Data de nascimento",
    "baptism_date": "Data do batismo",
    "acclamation_date": "Data da aclamação",
    "include_in_birthday_list": "Incluir na lista de aniversariantes",
    "sex": "Sexo",
    "birthplace": "Naturalidade",
    "profession": "Profissão",
    "email": "E-mail",
    "phone": "Telefone",
    "referred_by": "Indicado por",
    "father_name": "Nome do pai",
    "mother_name": "Nome da mãe",
    "spouse_name": "Nome do cônjuge",
    "marital_status": "Estado civil",
    "marriage_date": "Data do casamento",
    "is_active": "Ativo",
    "inactive_reason": "Motivo da inativação",
    "created_at": "Data de cadastro",
    "updated_at": "Última atualização",
    "deleted_at": "Data da remoção",
}
EXCLUDED_FIELDS = {
    "id", "cpf", "email", "phone", "photo", "father_name", "mother_name",
    "spouse_name", "referred_by", "inactive_reason",
}


class NoRedirect(HTTPRedirectHandler):
    """Require the final Metabase URL so the API key is never forwarded."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def apply_config(api, database):
    """Find the synced MDC table, then apply only changed metadata."""
    matches = [
        (source["name"], table)
        for source in api("/database?include=tables")["data"]
        if not database or source["name"] == database
        for table in source.get("tables", [])
        if table["name"] == "members_member" and table["schema"] == "public"
    ]
    if not matches:
        raise ValueError(
            "Tabela public.members_member não encontrada. Confira a conexão e "
            "aguarde a sincronização do banco no Metabase."
        )
    if len(matches) > 1:
        sources = ", ".join(name for name, _ in matches)
        raise ValueError(
            f"Mais de uma fonte contém a tabela: {sources}. "
            "Informe o nome exato da conexão como último argumento."
        )

    source_name, table = matches[0]
    table_path = f"/table/{table['id']}"
    metadata = api(
        f"{table_path}/query_metadata?include_hidden_fields=true"
        "&include_sensitive_fields=true&include_editable_data_model=true"
    )
    fields = {field["name"]: field for field in metadata["fields"]}
    missing = MEMBER_FIELDS.keys() - fields.keys()
    if missing:
        raise ValueError(
            f"Campos ainda não disponíveis: {', '.join(sorted(missing))}. "
            "Confira as migrações do MDC e sincronize o esquema no Metabase."
        )

    table_settings = {
        "display_name": "Cadastro de membros",
        "description": (
            "Inclui membros da igreja e cadastros do Natal Feliz. "
            "Use Membro da igreja para selecionar apenas membros e deixe "
            "Data da remoção vazia para excluir registros removidos."
        ),
    }
    updates = [(table_path, table, table_settings)]
    for name, display_name in MEMBER_FIELDS.items():
        field = fields[name]
        settings = {"display_name": display_name}
        if name in EXCLUDED_FIELDS:
            settings["visibility_type"] = "sensitive"  # Metabase's "Do not include".
        updates.append((f"/field/{field['id']}", field, settings))

    changed = 0
    for path, current, settings in updates:
        changes = {key: value for key, value in settings.items() if current.get(key) != value}
        if changes:
            api(path, changes)
            changed += 1
    print(f"{source_name} / Cadastro de membros: {changed} item(ns) atualizado(s).")


def main():
    """Configure an instance via its API using an administrator API key."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["config"])
    parser.add_argument("url", help="URL base do Metabase")
    parser.add_argument("token", nargs="?", help="Chave de API (ou METABASE_API_KEY)")
    parser.add_argument("database", nargs="?", help="Nome exato da conexão no Metabase")
    args = parser.parse_args()
    token = args.token or os.environ.get("METABASE_API_KEY")
    if not token or not token.strip() or "\n" in token or "\r" in token:
        parser.error("Informe uma chave de API do Metabase válida.")

    url = urlsplit(args.url)
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
    ):
        parser.error("Informe a URL base HTTP(S) do Metabase, sem credenciais ou parâmetros.")
    base = args.url.rstrip("/") + "/api"
    opener = build_opener(NoRedirect())

    def api(path, changes=None):
        headers = {"X-API-Key": token, "Accept": "application/json"}
        body = None
        if changes is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(changes).encode("utf-8")
        request = Request(base + path, body, headers, method="GET" if body is None else "PUT")
        try:
            with opener.open(request, timeout=30) as response:
                return json.load(response) if body is None else None
        except HTTPError as error:
            hint = ""
            if error.code in {401, 403}:
                hint = " Confira se a chave pertence ao grupo Administradores."
            elif 300 <= error.code < 400:
                hint = " Use a URL final do Metabase, sem redirecionamento."
            raise ValueError(f"{request.method} /api{path}: HTTP {error.code}.{hint}") from None

    try:
        apply_config(api, args.database)
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(f"Erro ao configurar o Metabase: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
