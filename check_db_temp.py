import mysql.connector

def check_students():
    try:
        conn = mysql.connector.connect(
            host="localhost", 
            user="root", 
            password="9340", 
            database="attendance_system"
        )
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT roll_no, full_name, capture_status FROM students")
        students = cursor.fetchall()
        print(f"Total students: {len(students)}")
        for s in students:
            print(s)
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    check_students()
