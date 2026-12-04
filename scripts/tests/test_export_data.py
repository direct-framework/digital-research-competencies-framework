from unittest.mock import Mock, call

import pytest

import export_data

def make_response(
    *,
    url="https://example.test/admin/main/skill/export/",
    text="",
    headers=None,
    content=b"",
    status_code=200,
):
    response = Mock()
    response.url = url
    response.text = text
    response.headers = headers or {}
    response.content = content
    response.status_code = status_code
    return response


def export_form(
    *,
    action="../submit/",
    csrf="form-token",
    include_csv=True,
):
    csrf_input = (
        f'<input type="hidden" name="csrfmiddlewaretoken" value="{csrf}">'
        if csrf is not None
        else ""
    )
    csv_option = (
        '<option value="csv-value"> CSV </option>' if include_csv else ""
    )
    return f"""
        <form action="{action}">
            {csrf_input}
            <input type="hidden" name="resource" value="0">
            <input type="checkbox" name="selected_fields" value="name">
            <select name="format">
                <option value="xls-value"> XLS </option>
                {csv_option}
            </select>
        </form>
    """


def test_export_form_collects_fields_checkboxes_and_format_options():
    parser = export_data.ExportForm()
    parser.feed(export_form())

    assert parser.action == "../submit/"
    assert parser.csrf == "form-token"
    assert parser.fields["resource"] == "0"
    assert parser.data_field_checkboxes == ["selected_fields"]
    assert parser.export_format_options == [
        ("xls-value", "XLS"),
        ("csv-value", "CSV"),
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://example.test", "https://example.test/"),
        ("https://example.test///", "https://example.test/"),
    ],
)
def test_validate_url_normalizes_trailing_slash(value, expected):
    assert export_data.validate_url(value) == expected


def test_validate_url_rejects_embedded_credentials():
    with pytest.raises(RuntimeError, match="Do not place credentials"):
        export_data.validate_url("https://user:password@example.test")


def test_export_model_posts_selected_fields_and_writes_csv(tmp_path):
    base_url = "https://example.test/"
    export_url = "https://example.test/admin/main/skill/export/"
    session = Mock()
    session.cookies.get.return_value = None
    session.get.return_value = make_response(text=export_form())
    session.post.return_value = make_response(
        url="https://example.test/admin/main/skill/export/",
        headers={"Content-Type": "text/csv"},
        content=b"name\nPython\n",
    )

    export_data.export_model(
        session, base_url, "skill", "/admin/main/skill/", tmp_path
    )

    session.get.assert_called_once_with(export_url, timeout=(10, 30))
    session.post.assert_called_once_with(
        "https://example.test/admin/main/skill/submit/",
        data={
            "csrfmiddlewaretoken": "form-token",
            "resource": "0",
            "format": "csv-value",
            "selected_fields": "on",
        },
        headers={"Referer": export_url},
        timeout=(10, 120),
        allow_redirects=True,
    )
    assert (tmp_path / "skill.csv").read_bytes() == b"name\nPython\n"


def test_export_model_uses_cookie_csrf_when_form_has_no_token(tmp_path):
    session = Mock()
    session.cookies.get.return_value = "cookie-token"
    session.get.return_value = make_response(
        text=export_form(csrf=None)
    )
    session.post.return_value = make_response(
        headers={"Content-Type": "text/csv"},
        content=b"name\nPython\n",
    )

    export_data.export_model(
        session, "https://example.test/", "skill",
        "/admin/main/skill/", tmp_path
    )

    assert session.post.call_args.kwargs["data"]["csrfmiddlewaretoken"] == (
        "cookie-token"
    )


def test_export_model_rejects_login_redirect_on_form_request(tmp_path):
    session = Mock()
    session.get.return_value = make_response(
        url="https://example.test/admin/login/"
    )

    with pytest.raises(RuntimeError, match="not authenticated"):
        export_data.export_model(
            session, "https://example.test/", "skill",
            "/admin/main/skill/", tmp_path
        )

    session.post.assert_not_called()


def test_export_model_rejects_missing_csrf_token(tmp_path):
    session = Mock()
    session.cookies.get.return_value = None
    session.get.return_value = make_response(
        text=export_form(csrf=None)
    )

    with pytest.raises(RuntimeError, match="CSRF token"):
        export_data.export_model(
            session, "https://example.test/", "skill",
            "/admin/main/skill/", tmp_path
        )

    session.post.assert_not_called()


def test_export_model_rejects_form_without_csv_option(tmp_path):
    session = Mock()
    session.get.return_value = make_response(
        text=export_form(include_csv=False)
    )

    with pytest.raises(RuntimeError, match="does not offer CSV"):
        export_data.export_model(
            session, "https://example.test/", "skill",
            "/admin/main/skill/", tmp_path
        )

    session.post.assert_not_called()


def test_export_model_rejects_login_redirect_after_submission(tmp_path):
    session = Mock()
    session.get.return_value = make_response(text=export_form())
    session.post.return_value = make_response(
        url="https://example.test/admin/login/"
    )

    with pytest.raises(RuntimeError, match="Session expired"):
        export_data.export_model(
            session, "https://example.test/", "skill",
            "/admin/main/skill/", tmp_path
        )


def test_export_model_rejects_non_csv_response(tmp_path):
    session = Mock()
    session.get.return_value = make_response(text=export_form())
    session.post.return_value = make_response(
        headers={"Content-Type": "text/html"},
        content=b"<html>not a CSV</html>",
    )

    with pytest.raises(RuntimeError, match="did not return CSV"):
        export_data.export_model(
            session, "https://example.test/", "skill",
            "/admin/main/skill/", tmp_path
        )

    assert not (tmp_path / "skill.csv").exists()


def test_logout_posts_csrf_token():
    session = Mock()
    session.cookies.get.return_value = "cookie-token"
    session.post.return_value = make_response()

    export_data.logout(session, "https://example.test/")

    session.post.assert_called_once_with(
        "https://example.test/accounts/logout/",
        data={"csrfmiddlewaretoken": "cookie-token"},
        headers={"Referer": "https://example.test/accounts/logout/"},
        timeout=(10, 30),
        allow_redirects=False,
    )


def test_logout_skips_request_without_csrf_token():
    session = Mock()
    session.cookies.get.return_value = None

    export_data.logout(session, "https://example.test/")

    session.post.assert_not_called()


def test_main_logs_in_exports_and_clears_session(
    monkeypatch, tmp_path
):
    import sys

    session = Mock()
    session.__enter__ = Mock(return_value=session)
    session.__exit__ = Mock(return_value=False)
    session.cookies.get.return_value = "cookie-token"
    session.get.return_value = make_response(
        url="https://example.test/admin/login/"
    )
    session.post.side_effect = [
        make_response(url="https://example.test/admin/"),
        make_response(url="https://example.test/accounts/logout/"),
    ]

    monkeypatch.setattr(sys, "argv", [
        "export_data.py",
        "--base-url", "https://example.test",
        "--output-dir", str(tmp_path),
    ])
    monkeypatch.setattr(export_data.requests, "Session", Mock(return_value=session))
    monkeypatch.setattr(
        export_data.getpass, "getpass", Mock(side_effect=["user", "password"])
    )
    monkeypatch.setattr(
        export_data, "EXPORT_MODELS",
        (("skill", "/admin/main/skill/"),),
    )
    export_model_mock = Mock()
    monkeypatch.setattr(export_data, "export_model", export_model_mock)

    assert export_data.main() == 0

    export_model_mock.assert_called_once_with(
        session,
        "https://example.test/",
        "skill",
        "/admin/main/skill/",
        tmp_path,
    )
    assert session.post.call_count == 2
    session.cookies.clear.assert_called_once()