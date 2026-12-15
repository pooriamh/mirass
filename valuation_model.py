"""Stable import path for the serialized feature-subset estimators."""


class FeatureModel:
    def __init__(self, estimator, columns):
        self.estimator = estimator
        self.columns = columns

    def predict(self, matrix):
        return self.estimator.predict(matrix[:, self.columns])
