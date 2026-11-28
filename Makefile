PYTHON ?= python3

DBC := example/dbc/test_can.dbc
OUT := example/codegen
HEADER := $(OUT)/dbc_codegen/test_can.hpp
SOURCE := $(OUT)/test_can_tests.cpp
TESTS := $(OUT)/test_can_tests

.PHONY: tests clean
tests: $(TESTS)
	./$(TESTS)

clean:
	$(RM) -r example/codegen

$(HEADER): $(DBC) dbctohpp.py dbcutils.py
	$(PYTHON) -B dbctohpp.py $< TestCan $@

$(SOURCE): $(DBC) dbctotests.py dbcutils.py
	$(PYTHON) -B dbctotests.py $< test_can TestCan $@

$(TESTS): $(SOURCE) $(HEADER)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++20 -I$(OUT) $(shell pkg-config --cflags catch2-with-main) $(SOURCE) $(LDFLAGS) $(shell pkg-config --libs catch2-with-main) $(LDLIBS) -o $@
