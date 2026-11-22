#include <cuda_runtime.h>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <random>
#include <stdexcept>
#include <vector>

namespace {
constexpr std::size_t rows = 256;
constexpr std::size_t words = 9;
constexpr unsigned repetitions = 15;
using Word = std::uint64_t;
using Clock = std::chrono::steady_clock;

void checked(cudaError_t error) {
    if (error != cudaSuccess) {
        throw std::runtime_error(cudaGetErrorString(error));
    }
}

__host__ __device__ unsigned column(std::size_t matrix) {
    return (matrix * 13 + 37) & 255;
}

__global__ void eliminate(Word* data, std::size_t count) {
    const std::size_t index = std::size_t(blockIdx.x) * blockDim.x + threadIdx.x;
    if (index >= count * rows || index % rows == 0) {
        return;
    }
    const auto matrix = index / rows;
    const auto pivot = data + matrix * rows * words;
    auto* row = data + index * words;
    const unsigned bit = column(matrix);
    if ((row[bit / 64] >> (bit % 64)) & 1) {
#pragma unroll
        for (std::size_t w = 0; w < words; ++w) {
            row[w] ^= pivot[w];
        }
    }
}

void eliminate_cpu(std::vector<Word>& input, std::size_t count) {
    for (std::size_t matrix = 0; matrix < count; ++matrix) {
        const auto bit = column(matrix);
        const auto pivot = input.data() + matrix * rows * words;
        for (auto* row = pivot + words; row != pivot + rows * words; row += words) {
            if ((row[bit / 64] >> (bit % 64)) & 1) {
                for (std::size_t w = 0; w < words; ++w) {
                    row[w] ^= pivot[w];
                }
            }
        }
    }
}

std::vector<Word> oracle(const std::vector<Word>& input) {
    auto answer = input;
    for (std::size_t index = 0; index < input.size() / words; ++index) {
        const std::size_t offset = index * words;
        const std::size_t left = (index / rows) * rows * words;
        const auto bit = column(index / rows);
        if (offset == left || !(input[offset + bit / 64] & (Word{1} << (bit % 64)))) {
            continue;
        }
        for (std::size_t w = 0; w < words; ++w) {
            Word value = 0;
            for (unsigned bit = 0; bit < 64; ++bit) {
                const bool a = (input[offset + w] >> bit) & 1;
                const bool b = (input[left + w] >> bit) & 1;
                value |= Word(a != b) << bit;
            }
            answer[offset + w] = value;
        }
    }
    return answer;
}

double micros(Clock::time_point start) {
    return std::chrono::duration<double, std::micro>(Clock::now() - start).count();
}

double median(std::vector<double> times) {
    std::sort(times.begin(), times.end());
    return times[times.size() / 2];
}

void bench(std::size_t count) {
    std::mt19937_64 random(327911 + count);
    std::vector<Word> input(count * rows * words);
    for (std::size_t i = 0; i < input.size(); ++i) {
        input[i] = random();
        if (i % words == words - 1) {
            input[i] &= 1;
        }
    }
    for (std::size_t matrix = 0; matrix < count; ++matrix) {
        const auto bit = column(matrix);
        input[matrix * rows * words + bit / 64] |= Word{1} << (bit % 64);
    }
    const auto expected = oracle(input);
    auto cpu = input;
    std::vector<Word> gpu(input.size());
    const auto bytes = input.size() * sizeof(Word);
    Word* device = nullptr;
    const auto allocated = Clock::now();
    checked(cudaMalloc(&device, bytes));
    const auto allocation = micros(allocated);
    std::vector<double> cpu_times, resident_times, transfer_times;
    constexpr unsigned threads = 256;
    const unsigned blocks = (count * rows + threads - 1) / threads;
    const auto submit = [&] {
        eliminate<<<blocks, threads>>>(device, count);
        checked(cudaGetLastError());
    };
    checked(cudaMemcpy(device, input.data(), bytes, cudaMemcpyHostToDevice));
    submit();
    checked(cudaDeviceSynchronize());
    for (unsigned repeat = 0; repeat < repetitions; ++repeat) {
        cpu = input;
        auto start = Clock::now();
        eliminate_cpu(cpu, count);
        cpu_times.push_back(micros(start));
        if (cpu != expected) {
            throw std::runtime_error("CPU result failed the independent bit oracle");
        }
        checked(cudaMemcpy(device, input.data(), bytes, cudaMemcpyHostToDevice));
        start = Clock::now();
        submit();
        checked(cudaDeviceSynchronize());
        resident_times.push_back(micros(start));
        checked(cudaMemcpy(gpu.data(), device, bytes, cudaMemcpyDeviceToHost));
        if (gpu != expected) {
            throw std::runtime_error("resident GPU result failed the independent bit oracle");
        }
        start = Clock::now();
        checked(cudaMemcpy(device, input.data(), bytes, cudaMemcpyHostToDevice));
        submit();
        checked(cudaMemcpy(gpu.data(), device, bytes, cudaMemcpyDeviceToHost));
        transfer_times.push_back(micros(start));
        if (gpu != expected) {
            throw std::runtime_error("transferred GPU result failed the independent bit oracle");
        }
    }
    checked(cudaFree(device));
    std::cout << count << ',' << bytes << ',' << median(cpu_times) << ',' << median(resident_times) << ','
              << median(transfer_times) << ',' << allocation << '\n';
}
}  // namespace

int main() {
    try {
        const auto start = Clock::now();
        checked(cudaFree(nullptr));
        std::cerr << "context_us=" << micros(start) << '\n';
        std::cout << "matrices,bytes,cpu_us,gpu_resident_us,gpu_round_trip_us,gpu_allocation_us\n";
        for (const auto count : {1, 16, 128, 1024}) {
            bench(count);
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
