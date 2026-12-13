from app.database import connect_database


def test_sqlite_connection_initializes_in_memory():
    connection = connect_database()
    try:
        cursor = connection.execute("SELECT 1")
        assert cursor.fetchone() == (1,)
    finally:
        connection.close()
