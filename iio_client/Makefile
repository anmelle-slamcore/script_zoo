CXX := g++
CXXFLAGS := -std=c++17

IIO_CLIENT_TARGET := iio_client

all: $(IIO_CLIENT_TARGET)

$(IIO_CLIENT_TARGET): iio_client.cpp
	$(CXX) $(CXXFLAGS) $< -o $@

clean:
	rm -f $(IIO_CLIENT_TARGET)

.PHONY: all clean
