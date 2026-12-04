PYTHON ?= python3
CATCH2_CFLAGS = $(shell pkg-config --cflags catch2-with-main)
CATCH2_LIBS = $(shell pkg-config --libs catch2-with-main)

DBC := tests/dbc/test_can.dbc
OUT := example/codegen
HEADER := $(OUT)/dbc_codegen/test_can.hpp
SOURCE := $(OUT)/dbc_unit_tests.cpp
UNIT_TESTS_DBC := $(OUT)/dbc_unit_tests
SUBSCRIBER_EXAMPLE := $(OUT)/dbc_subscriber

TEST_SOURCES := $(sort $(shell find tests -type f -name '*.cpp'))
TEST_RUNNER := tests/dbc_tests

.PHONY: dbc_generate subscriber_example subscriber_tests dbc_unit_tests clean
dbc_unit_tests: $(UNIT_TESTS_DBC)
	./$(UNIT_TESTS_DBC)

dbc_generate: $(HEADER)

subscriber_example: $(SUBSCRIBER_EXAMPLE)
	./$(SUBSCRIBER_EXAMPLE)

subscriber_tests: $(TEST_RUNNER)
	$(TEST_RUNNER)

clean:
	$(RM) -r example/codegen
	$(RM) -r tests/dbc_tests

$(HEADER): $(DBC) dbctohpp.py dbcutils.py LICENSE
	$(PYTHON) -B dbctohpp.py $< TestCan $@

$(SOURCE): $(DBC) dbctotests.py dbcutils.py LICENSE
	$(PYTHON) -B dbctotests.py $< test_can TestCan $@

$(UNIT_TESTS_DBC): $(SOURCE) $(HEADER)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++20 -I$(OUT) $(CATCH2_CFLAGS) $(SOURCE) $(LDFLAGS) $(CATCH2_LIBS) $(LDLIBS) -o $@

$(SUBSCRIBER_EXAMPLE): example/example_subscriber.cpp include/dbc_utils/dbc_subscriber.hpp $(HEADER)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++20 -Iinclude -I$(OUT) $< $(LDFLAGS) $(LDLIBS) -o $@

$(TEST_RUNNER): $(TEST_SOURCES) $(TEST_DIRS) $(HEADER) include/dbc_utils/dbc_subscriber.hpp Makefile
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++20 -Iinclude -I$(OUT) $(CATCH2_CFLAGS) $(TEST_SOURCES) $(LDFLAGS) $(CATCH2_LIBS) $(LDLIBS) -o $@
