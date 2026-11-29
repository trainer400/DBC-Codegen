PYTHON ?= python3

DBC := example/dbc/test_can.dbc
OUT := example/codegen
HEADER := $(OUT)/dbc_codegen/test_can.hpp
SOURCE := $(OUT)/test_can_tests.cpp
TESTS := $(OUT)/test_can_tests
SUBSCRIBER_TEST := $(OUT)/dbc_subscriber

.PHONY: tests generate subscriber_test clean
tests: $(TESTS)
	./$(TESTS)

generate: $(HEADER)

subscriber_test: $(SUBSCRIBER_TEST)
	./$(SUBSCRIBER_TEST)

clean:
	$(RM) -r example/codegen

$(HEADER): $(DBC) dbctohpp.py dbcutils.py LICENSE
	$(PYTHON) -B dbctohpp.py $< TestCan $@

$(SOURCE): $(DBC) dbctotests.py dbcutils.py LICENSE
	$(PYTHON) -B dbctotests.py $< test_can TestCan $@

$(TESTS): $(SOURCE) $(HEADER)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++20 -I$(OUT) $(shell pkg-config --cflags catch2-with-main) $(SOURCE) $(LDFLAGS) $(shell pkg-config --libs catch2-with-main) $(LDLIBS) -o $@

$(SUBSCRIBER_TEST): example/dbc_subscriber.cpp include/dbc_utils/dbc_subscriber.hpp $(HEADER)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++20 -Iinclude -I$(OUT) $< $(LDFLAGS) $(LDLIBS) -o $@
