CXX := g++
CXXFLAGS := -std=c++17

CAMERA_INCLUDES := \
	-I/usr/src/jetson_multimedia_api/argus/include \
	-I/usr/src/jetson_multimedia_api/include

CAMERA_LDFLAGS := -L/usr/lib/aarch64-linux-gnu/nvidia
CAMERA_LDLIBS := -lnvargus_socketclient -lnvbufsurface

CAMERA_TARGET := camera_usage_sample_nvargus
IMU_TARGET := imu_usage_sample

all: $(CAMERA_TARGET) $(IMU_TARGET)

$(CAMERA_TARGET): camera_usage_sample.cpp
	$(CXX) $(CXXFLAGS) $(CAMERA_INCLUDES) $< \
		$(CAMERA_LDFLAGS) $(CAMERA_LDLIBS) -o $@

$(IMU_TARGET): imu_usage_sample.cpp
	$(CXX) $(CXXFLAGS) $< -lboost_filesystem -o $@

clean:
	rm -f $(CAMERA_TARGET) $(IMU_TARGET)

.PHONY: all clean
