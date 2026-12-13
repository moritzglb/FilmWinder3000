#include <Arduino.h>
#include <Stepper.h>
#include <math.h>
#include <stdlib.h>

const int stepsPerRevolution = 2048;
const float minDistanceMm = 1.0f;
const float maxDistanceMm = 100.0f;

#define IN1 9
#define IN2 8
#define IN3 7
#define IN4 44

Stepper myStepper(stepsPerRevolution, IN1, IN3, IN2, IN4);

int direction = 1;
float distanceMm = 38.0f;
const float driveDiameterMm = 16.3f;
const int settlingMs = 100;

int stepsForDistance(float distance) {
    return lroundf(distance / (driveDiameterMm * PI) * stepsPerRevolution);
}

void printStatus() {
    Serial.print("STATUS direction=");
    Serial.print(direction == 1 ? "FORWARD" : "REVERSE");
    Serial.print(" distance_mm=");
    Serial.print(distanceMm, 2);
    Serial.print(" steps=");
    Serial.println(stepsForDistance(distanceMm));
}

void setup() {
    Serial.begin(9600);
    myStepper.setSpeed(10);
}

void loop() {
    if (Serial.available()) {
        String command = Serial.readStringUntil('\n');
        command.trim();

        int separator = command.indexOf(' ');
        String name = separator < 0 ? command : command.substring(0, separator);
        String argument = separator < 0 ? "" : command.substring(separator + 1);
        argument.trim();

        if (name == "PING" && argument.length() == 0) {
            Serial.println("PONG");
        }
        else if (name == "STATUS" && argument.length() == 0) {
            printStatus();
        }
        else if (name == "SET_DISTANCE") {
            const char *value = argument.c_str();
            char *end = nullptr;
            float requestedDistance = strtof(value, &end);
            if (value == end || *end != '\0' || !isfinite(requestedDistance) ||
                requestedDistance < minDistanceMm || requestedDistance > maxDistanceMm) {
                Serial.println("ERROR DISTANCE_RANGE_1_TO_100_MM");
            } else {
                distanceMm = requestedDistance;
                Serial.println("OK");
            }
        }
        else if (name == "SET_DIRECTION") {
            if (argument == "FORWARD") {
                direction = 1;
                Serial.println("OK");
            } else if (argument == "REVERSE") {
                direction = -1;
                Serial.println("OK");
            } else {
                Serial.println("ERROR DIRECTION_MUST_BE_FORWARD_OR_REVERSE");
            }
        }
        else if (name == "ADVANCE" && argument.length() == 0) {
            myStepper.step(stepsForDistance(distanceMm) * direction);
            delay(settlingMs);
            Serial.println("OK");
        } else {
            Serial.println("ERROR UNKNOWN_OR_INVALID_COMMAND");
        }
    }
}