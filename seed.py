"""Fictional demo data. Names and customers are invented; no real personal data.

Each day is designed so that marking Aino (c1) sick shows every outcome:
    b1 08:00 Koivisto (Kallio)   -> several candidates, ranked (Mikko best: familiar + nearby)
    b2 10:30 Laaksonen (Pasila)  -> exactly one candidate (Sara), with trade-offs
    b3 14:00 Rantanen (Kallio)   -> nobody eligible (cat allergy / busy / off shift)
                                    -> contact the customer to reschedule
"""

# One demo work week, Monday to Friday. Every weekday uses the same visit template below
# (ids get a day prefix: d1-b1 is b1 on Monday). Sick periods count calendar days.
DEMO_DATES = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]

# id, name, home_area, shift_start, shift_end, max_hours, allergies
CLEANERS = [
    ("c1", "Aino Virtanen", "Kallio", "08:00", "16:00", 7, ""),
    ("c2", "Mikko Lehtinen", "Sörnäinen", "08:00", "16:00", 7, "cat"),
    ("c3", "Sara Nieminen", "Töölö", "08:00", "16:00", 7, ""),
    ("c4", "Jussi Mäkelä", "Pasila", "10:00", "18:00", 6, "dog"),
    ("c5", "Linnea Korhonen", "Munkkiniemi", "08:00", "14:00", 5, ""),
    ("c6", "Elias Heikkinen", "Herttoniemi", "12:00", "20:00", 6, "cat,dog"),
]

# id, name, area, pets, previous cleaners, notes
CUSTOMERS = [
    ("cu1", "Perhe Koivisto", "Kallio", "", "c1,c2", "Avain avainlaatikossa, koodi tekstiviestillä."),
    ("cu2", "Laaksonen", "Pasila", "dog", "c1", "Koira on kotona ja ystävällinen."),
    ("cu3", "Rantanen", "Kallio", "cat", "c1", "Kissa piiloutuu makuuhuoneeseen."),
    ("cu4", "Hämäläinen", "Sörnäinen", "", "c2", ""),
    ("cu5", "Järvinen", "Herttoniemi", "", "c2", "Omat siivousaineet kaapissa."),
    ("cu6", "Lindqvist", "Töölö", "", "c3", ""),
    ("cu7", "Peltonen", "Kamppi", "cat", "c3", ""),
    ("cu8", "Saarinen", "Munkkiniemi", "dog", "c5", ""),
    ("cu9", "Toivonen", "Pitäjänmäki", "", "c5", "Portin koodi 1234 (demo)."),
    ("cu10", "Aaltonen", "Pasila", "", "c4", ""),
    ("cu11", "Berg", "Töölö", "cat", "c4", ""),
    ("cu12", "Heinonen", "Herttoniemi", "", "c6", ""),
    ("cu13", "Mattila", "Sörnäinen", "", "c6", "Hissi huollossa, 5. kerros."),
]

# Daily template: id, customer, cleaner, start, duration_min, service
VISITS = [
    ("b1", "cu1", "c1", "08:00", 120, "Ylläpitosiivous"),
    ("b2", "cu2", "c1", "10:30", 180, "Perussiivous"),
    ("b3", "cu3", "c1", "14:00", 120, "Ylläpitosiivous"),
    ("b4", "cu4", "c2", "10:30", 150, "Perussiivous"),
    ("b5", "cu5", "c2", "14:00", 90, "Ylläpitosiivous"),
    ("b6", "cu6", "c3", "08:00", 120, "Ylläpitosiivous"),
    ("b7", "cu7", "c3", "14:00", 120, "Ylläpitosiivous"),
    ("b8", "cu8", "c5", "10:30", 120, "Perussiivous"),
    ("b9", "cu9", "c5", "13:00", 60, "Ylläpitosiivous"),
    ("b10", "cu10", "c4", "10:00", 120, "Ylläpitosiivous"),
    ("b11", "cu11", "c4", "14:00", 180, "Suursiivous"),
    ("b12", "cu12", "c6", "12:00", 120, "Ylläpitosiivous"),
    ("b13", "cu13", "c6", "15:00", 180, "Perussiivous"),
]
