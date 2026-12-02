"""Isolated fixture tests, not empirical Northwind or model accuracy results."""
import tempfile
import sqlite3
import unittest
from pathlib import Path
from database import Database
from assistant import Assistant
from evaluate import security_tests, rows_match


class StubModel:
    def __init__(self, responses):
        self.responses=iter(responses)
        self.calls=0
    def generate(self,*args):
        self.calls+=1
        return next(self.responses)


class SystemTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'fixture.db'
        conn=sqlite3.connect(self.path)
        conn.executescript('''CREATE TABLE Customers(CustomerID INTEGER PRIMARY KEY, Country TEXT);
        CREATE TABLE Products(ProductID INTEGER PRIMARY KEY, ProductName TEXT, UnitPrice REAL);
        CREATE TABLE Orders(OrderID INTEGER PRIMARY KEY, OrderDate TEXT);
        CREATE TABLE "Order Details"(OrderID INTEGER,UnitPrice REAL,Quantity INTEGER,Discount REAL);
        INSERT INTO Customers VALUES(1,'Germany'),(2,'USA');
        INSERT INTO Products VALUES(1,'Tea',15),(2,'Coffee',25);
        INSERT INTO Orders VALUES(1,'2020-01-01');
        INSERT INTO "Order Details" VALUES(1,10,2,0.1);''')
        conn.close()
        self.db=Database(self.path,allowed_tables={'customers','products','orders','order details'})
    def tearDown(self): self.temp.cleanup()
    def test_security(self):
        for t in security_tests(self.db):
            with self.subTest(test=t['test']): self.assertTrue(t['passed'],str(t))
    def test_recovery(self):
        model=StubModel(['SELECT d.OrderDate FROM "Order Details" d JOIN Orders o ON d.OrderID=o.OrderID','SELECT o.OrderDate FROM "Order Details" d JOIN Orders o ON d.OrderID=o.OrderID','The order date is 2020-01-01.'])
        r=Assistant(self.db,model).ask('What is the order date?')
        self.assertEqual(r['status'],'SUCCESS');self.assertEqual(r['initial_status'],'HALLUCINATED_COLUMN');self.assertEqual(r['retry_count'],1);self.assertEqual(r['rows'],[('2020-01-01',)]);self.assertEqual(r['explanation_status'],'GENERATED');self.assertEqual(model.calls,3)
    def test_no_retry_on_unsafe(self):
        model=StubModel(['DELETE FROM Customers'])
        r=Assistant(self.db,model).ask('Delete customers')
        self.assertEqual(r['status'],'BLOCKED');self.assertEqual(r['retry_count'],0);self.assertEqual(model.calls,1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM Customers').rows,[(2,)])
    def test_empty_result(self):
        r=Assistant(self.db,StubModel(['SELECT ProductName FROM Products WHERE UnitPrice<0'])).ask('Negative prices?')
        self.assertEqual(r['status'],'SUCCESS');self.assertEqual(r['explanation_status'],'DETERMINISTIC')
    def test_retry_limit(self):
        model=StubModel(['SELECT bad FROM Products','SELECT stillbad FROM Products'])
        r=Assistant(self.db,model).ask('Products?')
        self.assertEqual(r['retry_count'],1);self.assertEqual(r['status'],'HALLUCINATED_COLUMN');self.assertEqual(model.calls,2)
    def test_explanation_failure(self):
        r=Assistant(self.db,StubModel(['SELECT COUNT(*) FROM Customers'])).ask('How many customers?')
        self.assertEqual(r['status'],'SUCCESS');self.assertEqual(r['explanation_status'],'ERROR')
    def test_result_matching(self):
        self.assertTrue(rows_match([(2,),(1,)],[(1,),(2,)]))
        self.assertFalse(rows_match([(2,),(1,)],[(1,),(2,)],True))
        self.assertFalse(rows_match([(1,),(1,)],[(1,),(2,)]))
    def test_limit(self):
        db=Database(self.path,max_rows=1,allowed_tables={'customers'})
        r=db.execute('SELECT * FROM Customers')
        self.assertTrue(r.truncated);self.assertEqual(len(r.rows),1)

if __name__=='__main__': unittest.main()
