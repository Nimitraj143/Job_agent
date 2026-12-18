from openpyxl import Workbook
wb = Workbook()
ws = wb.active
ws.title = "employees"
ws.append(["Employee Name", "Company Name", "Company Members", "Website", "Job Title", "Email"])
ws.append(["Asha Rao", "Acme Labs", 4, "example.com", "Founder", "asha@test.com"])
wb.save("sample.xlsx")
print("sample.xlsx created")
