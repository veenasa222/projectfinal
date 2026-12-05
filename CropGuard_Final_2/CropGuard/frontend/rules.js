/* Small, testable browser rules for optional climate input and unusual values. */
(function (root) {
  "use strict";
  root.CropGuardRules = {
    unusualParameters: function (values, ranges) {
      return Object.keys(values).filter(function (parameter) {
        const value = values[parameter], range = ranges[parameter];
        return value != null && range && (Number(value) < range[0] || Number(value) > range[1]);
      });
    },
    climatePayload: function (values, useDistrictDefaults) {
      return {
        temperature: useDistrictDefaults ? null : values.temperature,
        humidity: useDistrictDefaults ? null : values.humidity,
        rainfall: useDistrictDefaults ? null : values.rainfall
      };
    }
  };
})(typeof window !== "undefined" ? window : globalThis);
