import os
import csv
from datetime import datetime

# Change CMD color to green text on black background (cool look)
os.system("color 0a")

DATA_FILE = "study_data.csv"

def add_study_session():
    subject = input("Enter subject: ")
    duration = input("Enter duration (minutes): ")
    notes = input("Enter notes (optional): ")
    
    date = datetime.now().strftime("%Y-%m-%d %H:%M")
    
    with open(DATA_FILE, "a", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([date, subject, duration, notes])
    
    print("\033[92m✅ Study session added!\033[0m\n")

def view_study_history():
    try:
        with open(DATA_FILE, "r") as file:
            reader = csv.reader(file)
            print("\n📚 Study History:")
            for row in reader:
                print(f"Date: {row[0]}, Subject: {row[1]}, Duration: {row[2]} mins, Notes: {row[3]}")
    except FileNotFoundError:
        print("\033[91mNo study sessions yet!\033[0m\n")

def main():
    while True:
        print("\n--- SMART STUDY TRACKER ---")
        print("1. Add Study Session")
        print("2. View Study History")
        print("3. Exit")
        
        choice = input("Enter your choice: ")
        
        if choice == "1":
            add_study_session()
        elif choice == "2":
            view_study_history()
        elif choice == "3":
            print("Goodbye! 👋")
            break
        else:
            print("\033[91mInvalid choice, try again.\033[0m")

if __name__ == "__main__":
    main()