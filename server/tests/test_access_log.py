import logging

from mivzak import app as appmod


def test_query_removed_from_access_log():
    f = appmod._NoQueryInAccessLog()
    r = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                          ("1.2.3.4:0", "GET", "/yemot?k=SECRET&ApiPhone=055", "1.1", 200), None)
    f.filter(r)
    assert "SECRET" not in r.getMessage() and "/yemot" in r.getMessage()
