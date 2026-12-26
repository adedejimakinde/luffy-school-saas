"""The staff privacy notice: the starter text, until the school saves its own."""

STARTER = (
    "This notice says what the school keeps about you to pay you, and why.\n\n"
    "What we keep: your name, staff number, role, type of employment, start and end dates, bank "
    "account, Tax ID or NIN, pension fund administrator and RSA PIN, NHF number if you have one, "
    "and your pay and deductions.\n\n"
    "Why: to work out and pay your salary, and to send the right tax, pension and housing fund "
    "deductions to the right place, as the law asks an employer to.\n\n"
    "Who sees it: the proprietor, and the bursar or the principal if the proprietor allows it. "
    "Your bank account number goes to the school's bank with the payment, and your tax and "
    "pension numbers go to the state revenue service and your pension fund administrator. "
    "Classnode keeps the records for the school. Your account number and ID numbers are stored "
    "encrypted.\n\n"
    "How long: at least six years after the pay they are about.\n\n"
    "You can ask the school office to see what is kept about you and to correct anything wrong. "
    "You can also complain to the Nigeria Data Protection Commission."
)


def text_for(settings) -> str:
    return settings.privacy_notice or STARTER


__all__ = ["STARTER", "text_for"]
