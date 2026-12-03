# Smart College Transportation Management System
## Web Application with AI Route Optimization & Fleet Monitoring

---

### 1. Overview
A complete web platform connecting **Students**, **Administrators**, **Drivers**, and **Parents**. 
Includes student self-registration, administrator bus/route allotment, dynamic pickup & drop location change requests, driver manifests, parent alerts, and temporary stop auto-reversion.

---

### 2. Quick Run Instructions

#### Step 1: Start MySQL (XAMPP or Standalone)
Ensure MySQL is running on `127.0.0.1:3306`:
```powershell
& "C:\xampp\mysql\bin\mysqld.exe" --defaults-file="C:\xampp\mysql\bin\my.ini" --console
```

#### Step 2: Navigate to Project Directory
```powershell
cd C:\SE\SMART-TRANSIT
```

#### Step 3: Run Database Migrations & Seed Initial Data
```powershell
python manage.py migrate
python manage.py seed_data
```

#### Step 4: Start the Web Server
```powershell
python manage.py runserver 127.0.0.1:8000
```
Open your browser at: **[http://127.0.0.1:8000/](http://127.0.0.1:8000/)**

---

### 3. Demo User Accounts

| Role | Username | Password | Purpose |
| :--- | :--- | :--- | :--- |
| **Administrator** | `admin` | `admin123` | Allot buses to students, review location change requests |
| **Student (Allotted)** | `student1` | `student123` | Amal (Allotted BUS-05 on Irinjalakuda Express) |
| **New Student** | Self-register | - | Register with Name, Year, Department; awaits admin allotment |
| **Driver** | `driver1` | `driver123` | Suresh (Assigned BUS-05, live passenger manifest) |
| **Parent** | `parent1` | `parent123` | Joseph (Linked to Amal, receives automated alerts) |

---

### 4. Step-by-Step Workflow Walkthrough

1. **Student Registration**:
   - Visit `http://127.0.0.1:8000/login/` and click the **"Register as Student"** tab.
   - Enter First Name, Last Name, Academic Year (e.g. `2nd Year`), Department (e.g. `Computer Science & Engineering`), Student ID, Username, and Password.
   - Submit registration.

2. **Student Login (Before Allotment)**:
   - Log in using the newly created student credentials.
   - The student dashboard clearly displays the **"Bus Assignment Pending Administrator Allotment"** banner with student details and instructions.

3. **Administrator Allots Bus**:
   - Log out and sign in as **Administrator** (`admin` / `admin123`).
   - Navigate to **"Student Bus Allotment"** (`http://127.0.0.1:8000/admin/bus-allotment/`).
   - The registered student appears with the badge `Pending Allotment`.
   - Click **`[Allot Bus]`**.
   - Select Bus (e.g., `BUS-05`), Route (e.g., `RT-01`), Pickup Stop, and Drop Stop.
   - Click **Save & Confirm Allotment**.

4. **Student Dashboard Activated**:
   - Log back in as the student.
   - The dashboard now displays the allotted bus number, route name, scheduled pickup/drop times, interactive Leaflet route map, and the ability to submit **Pickup & Drop Location Change Requests**.

5. **Driver Manifest & Parent Portal**:
   - The assigned driver (`driver1` / `driver123`) immediately sees the updated passenger manifest.
   - Linked parents (`parent1` / `parent123`) view real-time notifications and transportation updates.

6. **Live bus tracking**:
   - Sign in as the driver and open the trip console. Start the morning trip (toward college) or the return trip.
   - Choose **Share my GPS** on a phone, or **Move one stop segment** / **Auto-move** when a GPS signal is not available. The bus position is stored and drawn on the route.
   - Sign in as `student1` or `parent1`. The dashboard shows whether the bus has not departed, is on the way, is delayed, is arriving, or has already passed the student’s stop, plus an estimated arrival time. The map marker refreshes every few seconds.
   - A driver delay notice is sent to the students on that bus and to their linked parents.
   - Administrators open **Live Fleet** to watch every bus and send a delay, route-change, or general notice to that bus’s passengers, parents, and driver.
   - When the bus comes within about 700 metres of a student’s active stop, the student and linked parents receive an approach alert.
