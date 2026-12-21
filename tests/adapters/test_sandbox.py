import pytest

from flint.adapters.sandbox import SandboxError, allowed_call, check_host


@pytest.mark.parametrize("url", [
    "http://localhost:1", "http://127.0.0.1:8000", "http://[::1]:8000", "http://shop.localhost",
    "http://api.staging.example.com", "http://shop.test", "https://qa.example.com/v1",
])
def test_local_and_staging_hosts_pass(url):
    check_host(url)


def test_production_host_refused():
    with pytest.raises(SandboxError) as e:
        check_host("https://api.example.com")
    assert "api.example.com" in str(e.value)
    assert "--allow-host" in str(e.value)


def test_a_look_alike_host_is_refused():
    with pytest.raises(SandboxError):
        check_host("https://stagingexample.com")


@pytest.mark.parametrize("url", [
    "https://dev.to", "https://test.com", "https://qa.com", "https://x.dev", "https://staging.com",
    "ftp://localhost/x", "file:///etc/passwd", "localhost:8000",
])
def test_registered_names_and_other_schemes_refused(url):
    with pytest.raises(SandboxError):
        check_host(url)


def test_label_below_the_registered_name_passes():
    check_host("https://staging.example.com")


def test_allow_host_overrides():
    check_host("https://api.example.com", {"api.example.com"})


def test_allowed_call_matches_method_and_path():
    patterns = ["GET /*", "POST /orders/*/pay"]
    assert allowed_call("GET", "/orders/1", patterns)
    assert allowed_call("POST", "/orders/7/pay", patterns)
    assert not allowed_call("POST", "/orders/7/cancel", patterns)


def test_delete_needs_a_pattern_that_names_it():
    assert not allowed_call("DELETE", "/orders/1", ["* /*"])
    assert allowed_call("DELETE", "/orders/1", ["DELETE /orders/*"])


def test_star_matches_one_segment_inside_a_pattern():
    assert allowed_call("POST", "/orders/7/pay", ["POST /orders/*/pay"])
    assert not allowed_call("POST", "/orders/7/x/pay", ["POST /orders/*/pay"])
    assert allowed_call("POST", "/orders/7/x/pay", ["POST /orders/**/pay"])
    assert allowed_call("POST", "/orders/pay", ["POST /orders/**/pay"])


def test_a_final_star_matches_the_rest_of_the_path():
    assert allowed_call("POST", "/orders/7/pay", ["POST /*"])
    assert allowed_call("POST", "/orders/7/pay", ["POST /orders/*"])
    assert not allowed_call("POST", "/orders", ["POST /orders/*"])
    assert not allowed_call("POST", "/admin/wipe", ["POST /orders/*"])


def test_dot_segments_never_pass():
    assert not allowed_call("POST", "/orders/../admin/wipe", ["POST /orders/*"])
    assert not allowed_call("POST", "/orders/../admin/wipe", ["POST /*"])
    assert not allowed_call("GET", "/orders/./1", ["GET /*"])
    assert not allowed_call("GET", "/orders/%2e%2e/admin", ["GET /*"])
