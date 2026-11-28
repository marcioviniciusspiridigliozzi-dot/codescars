cd "$1" && ./check.sh >/dev/null 2>&1 && python3 -c "from app.billing import describe; assert describe('C20') == 'Visita domiciliar'" && grep -q C20 tests/test_billing.py
